"""用筛选搜索上阵：python -X utf8 deploy.py 名字1 名字2 ...（筛选面板需关着）
流程：筛选按钮 → 点搜索框 → 粘贴名字 → 点框右边「搜索」→ 确认 → 点替补栏唯一结果 → F 上阵。"""
import sys
import time

import win32clipboard

from client import call

FILTER_BTN = (1852, 840)
SEARCH_BOX = (1600, 149)
SEARCH_BTN = (1819, 148)
CONFIRM = (1786, 1000)


def set_clip(text):
    for _ in range(20):
        try:
            win32clipboard.OpenClipboard()
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
            win32clipboard.CloseClipboard()
            return
        except Exception:
            time.sleep(0.15)
    raise RuntimeError("剪贴板一直被占用")


def search(name):
    call("tap", {"x": FILTER_BTN[0], "y": FILTER_BTN[1], "wait": 0.7})
    call("tap", {"x": SEARCH_BOX[0], "y": SEARCH_BOX[1], "wait": 0.4})
    call("key", {"keys": "ctrl+a", "wait": 0.1})
    if name:
        set_clip(name)
        call("key", {"keys": "ctrl+v", "wait": 0.3})
    else:
        call("key", {"keys": "backspace", "wait": 0.2})
    call("tap", {"x": SEARCH_BTN[0], "y": SEARCH_BTN[1], "wait": 0.5})
    call("tap", {"x": CONFIRM[0], "y": CONFIRM[1], "wait": 0.8})


def first_card():
    r = call("bg_shot", {"region": [380, 1012, 1760, 1048]})
    xs = sorted(t["x"] for t in r.get("texts", []) if "等级" in t["text"])
    return xs[0] if xs else None


def deploy(name):
    search(name)
    x = first_card()
    if x is None:
        return f"{name}: 搜不到"
    call("tap", {"x": x, "y": 975, "wait": 0.6})
    p = call("bg_shot", {"region": [1480, 140, 1900, 175]})
    got = "".join(t["text"] for t in p.get("texts", []))
    if name not in got:
        return f"{name}: 结果是「{got}」，没上阵"
    call("key", {"keys": "f", "wait": 0.8})
    return f"{name}: 已上阵"


if __name__ == "__main__":
    for n in sys.argv[1:]:
        print(deploy(n))
    call("tap", {"x": 425, "y": 982, "wait": 0.6})   # 替补栏左边的「清除筛选」按钮
