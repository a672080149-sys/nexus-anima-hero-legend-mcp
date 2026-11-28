"""桥接服务的 HTTP 客户端（普通权限，只用标准库）。"""
import json
import os
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("NA_BRIDGE_PORT", "47831"))


class BridgeError(RuntimeError):
    pass


def call(route, body=None, timeout=120):
    try:
        token = open(os.path.join(HERE, ".token"), encoding="utf-8").read().strip()
    except FileNotFoundError:
        raise BridgeError("桥接服务还没启动：双击 bridge/start_server.bat（UAC 点「是」）") from None
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/{route}",
                                 data=json.dumps(body or {}, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json", "X-NA-Token": token}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return json.loads(error.read().decode("utf-8"))
    except urllib.error.URLError as error:
        raise BridgeError(f"连不上桥接服务（{error.reason}）：双击 bridge/start_server.bat") from None


def look_text(result, min_score=0.5):
    """把 OCR 结果压成一行一行的「文字@x,y」。"""
    rows, cur, last = [], [], None
    for it in result.get("texts", []):
        if it["score"] < min_score:
            continue
        band = it["y"] // 18
        if last is not None and band != last:
            rows.append("  ".join(cur))
            cur = []
        cur.append(f"{it['text']}@{it['x']},{it['y']}")
        last = band
    if cur:
        rows.append("  ".join(cur))
    return "\n".join(rows)
