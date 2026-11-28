"""因缘精灵桥接服务（管理员权限运行）：截图、OCR、鼠标键盘输入。

游戏是管理员进程，普通权限发来的输入会被 Windows 拦掉，所以这个服务要用 start_server.bat 以管理员身份启动。
只监听 127.0.0.1，每次启动生成新 token 写到 .token。
所有坐标统一按 1920x1080 的「游戏画面坐标」，服务内部换算成实际窗口客户区坐标。
"""
import ctypes
import json
import os
import secrets
import sys
import threading
import time
import traceback
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    ctypes.windll.user32.SetProcessDPIAware()

import win32con  # noqa: E402
import win32gui  # noqa: E402
from PIL import ImageGrab  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.path.join(HERE, "shots")
os.makedirs(SHOTS, exist_ok=True)
PORT = int(os.environ.get("NA_BRIDGE_PORT", "47831"))
TOKEN = secrets.token_hex(16)
TITLE = "崩坏：因缘精灵"
REF_W, REF_H = 1920, 1080
user32 = ctypes.windll.user32
LOCK = threading.Lock()
_ocr = None


def ocr_engine():
    global _ocr
    if _ocr is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr = RapidOCR()
    return _ocr


# ---------- 窗口 ----------

def find_window():
    hits = []

    def cb(hwnd, _):
        if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd) == TITLE:
            hits.append(hwnd)
    win32gui.EnumWindows(cb, None)
    if not hits:
        raise RuntimeError("找不到游戏窗口「崩坏：因缘精灵」，游戏开着吗？")
    return hits[0]


def client_rect(hwnd):
    l, t, r, b = win32gui.GetClientRect(hwnd)
    x, y = win32gui.ClientToScreen(hwnd, (0, 0))
    return x, y, r - l, b - t


def focus(hwnd):
    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        time.sleep(0.4)
    if win32gui.GetForegroundWindow() != hwnd:
        # Alt 键技巧：让 SetForegroundWindow 不被系统拒绝
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 2, 0)
        try:
            win32gui.SetForegroundWindow(hwnd)
        except Exception:
            pass
        time.sleep(0.3)


def to_screen(x, y):
    hwnd = find_window()
    cx, cy, w, h = client_rect(hwnd)
    return hwnd, int(cx + x * w / REF_W), int(cy + y * h / REF_H)


# ---------- 输入（SendInput） ----------

class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def _send(inp):
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def mouse_flag(flag, data=0):
    inp = INPUT(type=0)
    inp.u.mi = MOUSEINPUT(0, 0, data, flag, 0, None)
    _send(inp)


def move(sx, sy):
    user32.SetCursorPos(sx, sy)


BUTTONS = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}

VK = {"esc": 0x1B, "enter": 0x0D, "space": 0x20, "tab": 0x09, "backspace": 0x08, "shift": 0x10, "ctrl": 0x11,
      "alt": 0x12, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
      **{f"f{i}": 0x6F + i for i in range(1, 13)}}


def vk_of(name):
    name = name.lower()
    if name in VK:
        return VK[name]
    if len(name) == 1:
        return ord(name.upper())
    raise ValueError(f"不认识的按键：{name}")


def key_event(vk, up=False):
    inp = INPUT(type=1)
    scan = user32.MapVirtualKeyW(vk, 0)
    inp.u.ki = KEYBDINPUT(vk, scan, 0x0002 if up else 0, 0, None)
    _send(inp)


# ---------- 动作 ----------

def act_status(body):
    hwnd = find_window()
    x, y, w, h = client_rect(hwnd)
    return {"admin": bool(ctypes.windll.shell32.IsUserAnAdmin()), "window": {"x": x, "y": y, "w": w, "h": h},
            "foreground": win32gui.GetForegroundWindow() == hwnd, "ref": [REF_W, REF_H]}


def grab():
    hwnd = find_window()
    focus(hwnd)
    x, y, w, h = client_rect(hwnd)
    img = ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True).convert("RGB")
    if img.size != (REF_W, REF_H):
        img = img.resize((REF_W, REF_H))
    return img


def run_ocr(img, region=None, scale=1):
    import numpy as np
    ox, oy = 0, 0
    if region:
        ox, oy, x2, y2 = region
        img = img.crop((ox, oy, x2, y2))
    if scale and scale != 1:
        img = img.resize((int(img.width * scale), int(img.height * scale)))
    res, _ = ocr_engine()(np.array(img))
    items = []
    for box, text, score in res or []:
        xs = [p[0] / (scale or 1) for p in box]
        ys = [p[1] / (scale or 1) for p in box]
        items.append({"text": text, "x": int(sum(xs) / 4) + ox, "y": int(sum(ys) / 4) + oy,
                      "box": [int(min(xs)) + ox, int(min(ys)) + oy, int(max(xs)) + ox, int(max(ys)) + oy],
                      "score": round(float(score), 2)})
    items.sort(key=lambda it: (it["y"] // 18, it["x"]))
    return items


def act_shot(body):
    img = grab()
    stamp = time.strftime("%H%M%S")
    path = os.path.join(SHOTS, "last.png")
    img.save(path)
    if body.get("keep"):
        img.save(os.path.join(SHOTS, f"shot-{time.strftime('%m%d')}-{stamp}.png"))
    out = {"screenshot": path}
    if body.get("ocr", True):
        out["texts"] = run_ocr(img, body.get("region"), float(body.get("scale", 1)))
    return out


def act_tap(body):
    hwnd, sx, sy = to_screen(body["x"], body["y"])
    focus(hwnd)
    down, up = BUTTONS[body.get("button", "left")]
    for _ in range(int(body.get("times", 1))):
        move(sx, sy)
        time.sleep(0.05)
        mouse_flag(down)
        time.sleep(float(body.get("hold", 0.08)))
        mouse_flag(up)
        time.sleep(0.12)
    time.sleep(float(body.get("wait", 0.5)))
    return {"ok": True}


def act_drag(body):
    hwnd, sx, sy = to_screen(body["x1"], body["y1"])
    _, ex, ey = to_screen(body["x2"], body["y2"])
    focus(hwnd)
    down, up = BUTTONS[body.get("button", "left")]
    move(sx, sy)
    time.sleep(0.08)
    mouse_flag(down)
    time.sleep(0.25)
    steps = int(body.get("steps", 25))
    dur = float(body.get("duration", 0.6))
    for i in range(1, steps + 1):
        move(int(sx + (ex - sx) * i / steps), int(sy + (ey - sy) * i / steps))
        time.sleep(dur / steps)
    time.sleep(0.25)
    mouse_flag(up)
    time.sleep(float(body.get("wait", 0.5)))
    return {"ok": True}


def act_scroll(body):
    hwnd, sx, sy = to_screen(body.get("x", 960), body.get("y", 540))
    focus(hwnd)
    move(sx, sy)
    time.sleep(0.05)
    amount = int(body.get("amount", -3))
    for _ in range(abs(amount)):
        mouse_flag(0x0800, ctypes.c_ulong(120 if amount > 0 else -120).value)
        time.sleep(0.08)
    time.sleep(float(body.get("wait", 0.4)))
    return {"ok": True}


def act_key(body):
    hwnd = find_window()
    focus(hwnd)
    keys = body["keys"] if isinstance(body["keys"], list) else str(body["keys"]).split("+")
    vks = [vk_of(k.strip()) for k in keys]
    for vk in vks:
        key_event(vk)
        time.sleep(0.03)
    time.sleep(float(body.get("hold", 0.08)))
    for vk in reversed(vks):
        key_event(vk, up=True)
        time.sleep(0.03)
    time.sleep(float(body.get("wait", 0.4)))
    return {"ok": True}


def act_tap_text(body):
    """按文字点：OCR 找包含 text 的项（index 选第几个），点它的中心。"""
    img = grab()
    items = run_ocr(img, body.get("region"))
    want = body["text"]
    hits = [it for it in items if want in it["text"]]
    if not hits:
        return {"ok": False, "error": f"画面上没找到「{want}」", "texts": [it["text"] for it in items][:80]}
    hit = hits[min(int(body.get("index", 0)), len(hits) - 1)]
    act_tap({"x": hit["x"] + int(body.get("dx", 0)), "y": hit["y"] + int(body.get("dy", 0)),
             "wait": body.get("wait", 0.6)})
    return {"ok": True, "clicked": hit, "matches": len(hits)}


def act_bg_shot(body):
    """后台截图：PrintWindow(PW_RENDERFULLCONTENT)，不把窗口调到前台。"""
    import win32ui
    from PIL import Image
    hwnd = find_window()
    _, _, w, h = client_rect(hwnd)
    hdc = win32gui.GetWindowDC(hwnd)
    src = win32ui.CreateDCFromHandle(hdc)
    mem = src.CreateCompatibleDC()
    bmp = win32ui.CreateBitmap()
    bmp.CreateCompatibleBitmap(src, w, h)
    mem.SelectObject(bmp)
    ok = user32.PrintWindow(hwnd, mem.GetSafeHdc(), 3)  # PW_CLIENTONLY | PW_RENDERFULLCONTENT
    info = bmp.GetInfo()
    img = Image.frombuffer("RGB", (info["bmWidth"], info["bmHeight"]), bmp.GetBitmapBits(True), "raw", "BGRX", 0, 1)
    win32gui.DeleteObject(bmp.GetHandle())
    mem.DeleteDC()
    src.DeleteDC()
    win32gui.ReleaseDC(hwnd, hdc)
    if img.size != (REF_W, REF_H):
        img = img.resize((REF_W, REF_H))
    path = os.path.join(SHOTS, "bg.png")
    img.save(path)
    out = {"screenshot": path, "printwindow": ok, "foreground": win32gui.GetForegroundWindow() == hwnd}
    if body.get("ocr", True):
        out["texts"] = run_ocr(img, body.get("region"), float(body.get("scale", 1)))
    return out


def act_bg_tap(body):
    """后台点击：PostMessage 鼠标消息到游戏窗口，不动真实鼠标。"""
    hwnd = find_window()
    _, _, w, h = client_rect(hwnd)
    cx, cy = int(body["x"] * w / REF_W), int(body["y"] * h / REF_H)
    lp = (cy << 16) | (cx & 0xFFFF)
    if body.get("activate", True):
        win32gui.PostMessage(hwnd, win32con.WM_ACTIVATE, win32con.WA_ACTIVE, 0)
    win32gui.PostMessage(hwnd, win32con.WM_MOUSEMOVE, 0, lp)
    time.sleep(0.05)
    win32gui.PostMessage(hwnd, win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, lp)
    time.sleep(float(body.get("hold", 0.08)))
    win32gui.PostMessage(hwnd, win32con.WM_LBUTTONUP, 0, lp)
    time.sleep(float(body.get("wait", 0.5)))
    return {"ok": True, "client": [cx, cy]}


ROUTES = {"bg_shot": act_bg_shot, "bg_tap": act_bg_tap,
"status": act_status, "shot": act_shot, "tap": act_tap, "drag": act_drag, "scroll": act_scroll,
          "key": act_key, "tap_text": act_tap_text}


VIEW_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>小克玩因缘精灵</title>
<style>body{margin:0;background:#111;color:#ccc;font:13px sans-serif;display:flex;flex-direction:column;height:100vh}
#bar{padding:4px 8px}#wrap{flex:1;display:flex;align-items:center;justify-content:center;min-height:0}
img{max-width:100%;max-height:100%;aspect-ratio:16/9;cursor:crosshair;user-select:none}</style></head><body>
<div id="bar">小克玩因缘精灵 · 点击/右键/拖动/滚轮/键盘都会发给游戏 · <label><input type="checkbox" id="ctl" checked>允许我操作</label> · <span id="fps"></span></div>
<div id="wrap"><img id="v" draggable="false"></div>
<script>
const T="__TOKEN__",v=document.getElementById("v"),ctl=document.getElementById("ctl");let n=0,t0=Date.now();
function next(){const i=new Image();i.onload=()=>{v.src=i.src;n++;if(Date.now()-t0>2000){document.getElementById("fps").textContent=(n*1000/(Date.now()-t0)).toFixed(1)+" fps";n=0;t0=Date.now()}setTimeout(next,30)};i.onerror=()=>setTimeout(next,1000);i.src="/frame.jpg?t="+T+"&_="+Date.now()}
next();
function pos(e){const r=v.getBoundingClientRect();return[Math.round((e.clientX-r.left)/r.width*1920),Math.round((e.clientY-r.top)/r.height*1080)]}
function post(route,body){if(!ctl.checked)return;fetch("/"+route,{method:"POST",headers:{"X-NA-Token":T},body:JSON.stringify(body)})}
let down=null;v.addEventListener("contextmenu",e=>e.preventDefault());
v.addEventListener("mousedown",e=>{down={p:pos(e),b:e.button}});
v.addEventListener("mouseup",e=>{if(!down)return;const p=pos(e),d=down;down=null;
 if(Math.hypot(p[0]-d.p[0],p[1]-d.p[1])>15)post("drag",{x1:d.p[0],y1:d.p[1],x2:p[0],y2:p[1],wait:0});
 else post("tap",{x:p[0],y:p[1],button:d.b==2?"right":"left",wait:0})});
v.addEventListener("wheel",e=>{e.preventDefault();const p=pos(e);post("scroll",{x:p[0],y:p[1],amount:e.deltaY>0?-1:1,wait:0})},{passive:false});
document.addEventListener("keydown",e=>{const m={Escape:"esc",Enter:"enter"," ":"space",Tab:"tab"};const k=m[e.key]||(e.key.length==1?e.key:e.key.toLowerCase());if(/^(f\\d+|[a-z0-9]|esc|enter|space|tab)$/i.test(k)){e.preventDefault();post("key",{keys:k,wait:0})}});
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        sys.stdout.write("%s %s\n" % (time.strftime("%H:%M:%S"), fmt % args))

    def _reply(self, code, obj):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        from urllib.parse import parse_qs, urlparse
        url = urlparse(self.path)
        if parse_qs(url.query).get("t", [""])[0] != TOKEN:
            return self._reply(403, {"error": "token 不对"})
        if url.path == "/view":
            data = VIEW_HTML.replace("__TOKEN__", TOKEN).encode("utf-8")
            ctype = "text/html; charset=utf-8"
        elif url.path == "/frame.jpg":
            import io
            try:
                hwnd = find_window()
                x, y, w, h = client_rect(hwnd)
                img = ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True).convert("RGB").resize((1280, 720))
            except Exception as error:
                from PIL import Image, ImageDraw
                img = Image.new("RGB", (1280, 720), (30, 30, 30))
                ImageDraw.Draw(img).text((40, 340), f"no game window: {error}", fill=(255, 255, 255))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=75)
            data, ctype = buf.getvalue(), "image/jpeg"
        else:
            return self._reply(404, {"error": "没有这个页面"})
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.headers.get("X-NA-Token") != TOKEN:
            return self._reply(403, {"error": "token 不对"})
        route = self.path.strip("/")
        fn = ROUTES.get(route)
        if not fn:
            return self._reply(404, {"error": f"没有这个接口：{route}"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0)) or 0) or b"{}")
            with LOCK:
                return self._reply(200, fn(body))
        except Exception as error:
            traceback.print_exc()
            return self._reply(500, {"error": f"{type(error).__name__}: {error}"})


def main():
    with open(os.path.join(HERE, ".token"), "w", encoding="utf-8") as f:
        f.write(TOKEN)
    with open(os.path.join(HERE, "打开游戏画面.url"), "w", encoding="ascii") as f:
        f.write(f"[InternetShortcut]\r\nURL=http://127.0.0.1:{PORT}/view?t={TOKEN}\r\n")
    print(f"na-bridge 监听 127.0.0.1:{PORT}，管理员={bool(ctypes.windll.shell32.IsUserAnAdmin())}")
    threading.Thread(target=ocr_engine, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
