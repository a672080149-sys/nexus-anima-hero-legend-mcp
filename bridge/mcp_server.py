"""因缘精灵·英雄传奇 MCP（普通权限，转发到管理员权限的 na-bridge）。

.mcp.json：uv run --no-project --with "mcp<2" --with pillow python bridge/mcp_server.py
坐标一律按 1920x1080 游戏画面坐标。
"""
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
KB = os.path.join(os.path.dirname(HERE), "knowledge")

from mcp.server.fastmcp import FastMCP, Image  # noqa: E402

from client import BridgeError, call, look_text  # noqa: E402

mcp = FastMCP("nexus-anima")


def _call(route, body=None):
    try:
        return call(route, body or {})
    except BridgeError as error:
        return {"error": str(error)}


def _image(path, scale):
    from PIL import Image as PILImage
    img = PILImage.open(path).convert("RGB")
    if scale != 1:
        img = img.resize((int(img.width * scale), int(img.height * scale)))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=82)
    return Image(data=buf.getvalue(), format="jpeg")


@mcp.tool()
def na_status() -> str:
    """桥接服务状态：是否管理员、游戏窗口位置大小、是否在前台。"""
    return json.dumps(_call("status"), ensure_ascii=False)


@mcp.tool()
def na_look(image: bool = False, region: list[int] | None = None, scale: float = 0.5):
    """看当前画面：返回 OCR 文字，每行「文字@x,y」（1920x1080 坐标，可直接拿去 na_tap）。
    image=True 时附带截图（scale 缩放，默认一半）；region=[x1,y1,x2,y2] 只识别这块区域。
    图标、精灵站位、颜色这类 OCR 读不出来的要 image=True 看图。"""
    res = _call("shot", {"region": region} if region else {})
    if "error" in res:
        return json.dumps(res, ensure_ascii=False)
    text = look_text(res) or "（没识别到文字）"
    if image:
        return [text, _image(res["screenshot"], scale)]
    return text


@mcp.tool()
def na_shot(region: list[int] | None = None, scale: float = 0.5, keep: bool = False):
    """只截图不 OCR。region=[x1,y1,x2,y2] 时裁出这块并按原尺寸返回（看小字、图标用）；keep=True 另存一份带时间的。"""
    res = _call("shot", {"ocr": False, "keep": keep})
    if "error" in res:
        return json.dumps(res, ensure_ascii=False)
    if region:
        from PIL import Image as PILImage
        img = PILImage.open(res["screenshot"]).crop(tuple(region))
        crop = os.path.join(HERE, "shots", "crop.png")
        img.save(crop)
        return _image(crop, 1)
    return _image(res["screenshot"], scale)


@mcp.tool()
def na_tap(x: int, y: int, button: str = "left", times: int = 1, wait: float = 0.5) -> str:
    """点击游戏画面坐标 (x,y)（1920x1080）。button=left/right；times=连点次数；wait=点完等几秒。"""
    return json.dumps(_call("tap", {"x": x, "y": y, "button": button, "times": times, "wait": wait}), ensure_ascii=False)


@mcp.tool()
def na_tap_text(text: str, index: int = 0, dx: int = 0, dy: int = 0, region: list[int] | None = None) -> str:
    """按文字点击：OCR 找到包含 text 的第 index 个文字，点它中心（dx/dy 偏移）。找不到会返回画面上的文字。"""
    body = {"text": text, "index": index, "dx": dx, "dy": dy}
    if region:
        body["region"] = region
    return json.dumps(_call("tap_text", body), ensure_ascii=False)


@mcp.tool()
def na_drag(x1: int, y1: int, x2: int, y2: int, duration: float = 0.6) -> str:
    """拖动：从 (x1,y1) 按住拖到 (x2,y2)。用来摆精灵站位、拖装备、拖心象技能卡。"""
    return json.dumps(_call("drag", {"x1": x1, "y1": y1, "x2": x2, "y2": y2, "duration": duration}), ensure_ascii=False)


@mcp.tool()
def na_scroll(amount: int = -3, x: int = 960, y: int = 540) -> str:
    """在 (x,y) 滚轮滚动，amount 负数向下、正数向上（每格 120）。"""
    return json.dumps(_call("scroll", {"amount": amount, "x": x, "y": y}), ensure_ascii=False)


@mcp.tool()
def na_key(keys: str, hold: float = 0.08) -> str:
    """按键：如 "esc"、"enter"、"space"、"f"、"alt+f4"（组合用 +）。hold=按住秒数。"""
    return json.dumps(_call("key", {"keys": keys, "hold": hold}), ensure_ascii=False)


# ---------- 知识库 ----------

def _kb_chunks():
    """把知识库拆成可检索的小块：JSON 里每个对象一块，md 每个段落/表格行一块。"""
    chunks = []
    for name in sorted(os.listdir(KB)):
        path = os.path.join(KB, name)
        if name.endswith(".json"):
            data = json.load(open(path, encoding="utf-8"))

            def walk(node, where):
                if isinstance(node, dict):
                    if any(k in node for k in ("name", "名字", "名称")):
                        chunks.append((f"{name}:{where}", json.dumps(node, ensure_ascii=False)))
                        return
                    for k, v in node.items():
                        walk(v, f"{where}/{k}" if where else k)
                elif isinstance(node, list):
                    if node and all(isinstance(v, str) for v in node):
                        chunks.append((f"{name}:{where}", "、".join(node)))
                    else:
                        for v in node:
                            walk(v, where)
                elif isinstance(node, str) and len(node) > 0:
                    chunks.append((f"{name}:{where}", node))
            walk(data, "")
        elif name.endswith(".md"):
            section = ""
            for line in open(path, encoding="utf-8"):
                line = line.rstrip()
                if line.startswith("#"):
                    section = line.lstrip("# ")
                elif line.strip() and not set(line) <= set("|-: "):
                    chunks.append((f"{name}:{section}", line))
    return chunks


@mcp.tool()
def na_kb(query: str, limit: int = 15) -> str:
    """查英雄传奇知识库（元理、精灵图鉴、心象、明星精灵、护符道具、情节转折、升级卡、规则）。
    query 用空格分多个关键词，全部命中的排前面。例：na_kb("光明 元理")、na_kb("框框蛇")、na_kb("对赌")。"""
    words = [w for w in re.split(r"\s+", query.strip()) if w]
    scored = []
    for where, text in _kb_chunks():
        hay = where + " " + text
        hit = sum(1 for w in words if w.lower() in hay.lower())
        if hit:
            scored.append((-hit, len(text), where, text))
    scored.sort()
    if not scored:
        return f"知识库里没有「{query}」"
    return "\n".join(f"[{w}] {t}" for _, _, w, t in scored[:limit])


@mcp.tool()
def na_kb_file(name: str) -> str:
    """读整份知识库文件：README.md / game_basics.md / hero_legend_rules.md / yuanli.json / spirits.json /
    characters.json / star_spirits.json / items.json。"""
    path = os.path.join(KB, os.path.basename(name))
    if not os.path.exists(path):
        return "可选文件：" + "、".join(n for n in os.listdir(KB) if n.endswith((".md", ".json")))
    return open(path, encoding="utf-8").read()


# ---------- 高层接口（不看截图，推荐优先用） ----------

def _g(fn, *a):
    import game
    try:
        return json.dumps(fn(game)(*a), ensure_ascii=False)
    except BridgeError as error:
        return json.dumps({"error": str(error)}, ensure_ascii=False)
    except Exception as error:
        return json.dumps({"error": f"{type(error).__name__}: {error}"}, ensure_ascii=False)


@mcp.tool()
def hl_state() -> str:
    """读当前页面（后台截图+OCR，不抢鼠标）：page=star_select/plot_twist/shop/premium_shop/deploy/battle/unknown，
    以及回合 round、演技币 coins、挑战生命 lives、商店卡(名字/说明/价格)、情节转折选项(名字/说明/标签)、
    明星精灵选项(medal=True 表示没通关过，优先选)、明星和元理档位等。"""
    return _g(lambda g: g.state)


@mcp.tool()
def hl_buy(keys: list[str]) -> str:
    """商店或专属高端定制里买卡：keys 是卡名片段或序号（0 起），可一次买多张。用户习惯：一般不刷新、按需买、存钱。
    买完会逐张核对：ok=False 时看 failed，别急着离开（专属商店离开后就买不到了）。"""
    return _g(lambda g: g.buy, *keys)


@mcp.tool()
def hl_pick(key: str) -> str:
    """情节转折 / 明星精灵：按名字片段或序号选一张并确认。"""
    return _g(lambda g: g.pick, key)


@mcp.tool()
def hl_reroll(index: int) -> str:
    """情节转折第 index 张（0 起）免费刷新（每张只能一次）。"""
    return _g(lambda g: g.reroll, index)


@mcp.tool()
def hl_deploy(names: list[str]) -> str:
    """按名字上阵精灵（用右下筛选的搜索，不翻替补栏）。编队页用。"""
    return _g(lambda g: g.deploy, *names)


@mcp.tool()
def hl_use_item(x: int, y: int) -> str:
    """把左上道具栏第一件拖到棋盘 (x,y)：对准目标精灵的身体或脚下地格，别和敌人重叠。消耗品/指定升级都这样用。"""
    return _g(lambda g: g.use_item, x, y)


@mcp.tool()
def hl_items() -> str:
    """读左上道具栏：每格名字和说明；unequipped=还没装备/使用的件数。捡完战利品、开完盲盒后要把护符都装上。"""
    return _g(lambda g: g.items)


@mcp.tool()
def hl_equip_to(item: str, spirit: str, nth: int = 0) -> str:
    """把道具栏里的 item（护符/消耗品/指定升级/印记，名字片段）给棋盘上的精灵 spirit（名字）。自动找精灵位置并核对。
    同名有多件时 nth 选第几件（0 起）——装第二个同名印记要传 nth=1，否则会把第一件挪走。"""
    return _g(lambda g: g.equip_to, item, spirit, nth)


@mcp.tool()
def hl_board() -> str:
    """扫描棋盘，返回每个单位名字→坐标（含敌人）。站位调整/拖装备前可用。"""
    return _g(lambda g: g.board_scan)


@mcp.tool()
def hl_start_run() -> str:
    """英雄传奇首页一键开局（常规拍摄），停在明星精灵选择。录像要先开再开局。"""
    return _g(lambda g: g.start_run)


@mcp.tool()
def hl_settle(go_on: bool = False) -> str:
    """「挑战成功」页：默认结算离开并点回首页（返回胜负场次、星光之道进度）；go_on=True 继续挑战。"""
    return _g(lambda g: g.settle, go_on)


@mcp.tool()
def hl_heroes() -> str:
    """开局上心象：用户固定带 珠理、美丽双马尾、琪亚娜（心象列表第一排第一、第三，第二排第一）。"""
    return _g(lambda g: g.heroes)


@mcp.tool()
def hl_note(text: str) -> str:
    """把当前的想法写进录像的思考日志（做视频用）：为什么选这个、局面怎么样。每个关键决定前写一条。"""
    return _g(lambda g: lambda t: {"t": g.note(t)}, text)


@mcp.tool()
def hl_leave() -> str:
    """离开专属高端定制（确认离开）或收起商店，回到编队页。"""
    return _g(lambda g: g.leave)


@mcp.tool()
def hl_fight(timeout: int = 240) -> str:
    """开始对决并等到下一个决策页面（商店/情节转折/明星/结算），返回状态。左边掉的金币开打时会自动收。"""
    return _g(lambda g: g.fight, timeout)


if __name__ == "__main__":
    mcp.run()
