"""英雄传奇编队界面：按头像认出替补栏里的全部精灵（翻页读完）。

头像模板存在 portraits/<名字>.png。认不出的头像会点一下读右侧详情面板的名字，学会后存模板，下次直接认。
用法：python -X utf8 bench.py            读完整个替补栏
      python -X utf8 bench.py find 名字   翻到这只精灵并点开它（打印坐标）
"""
import json
import os
import re
import sys

import numpy as np
from PIL import Image

from client import call

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(HERE, "portraits")
os.makedirs(LIB, exist_ok=True)
CARD_Y = 975            # 点卡片的 y
LEVEL_REGION = [380, 1012, 1760, 1048]
PANEL_NAME = [1480, 140, 1900, 260]
NOTCH_PER_PAGE = 44     # 每格滚轮约 28px，卡片间距 112px，一页 11 张
MATCH_MAX = 22.0        # 平均像素差小于这个算同一只


def _feat(img):
    return np.asarray(img.convert("RGB").resize((40, 40)), dtype=np.float32)


def _crop(shot, x):
    return shot.crop((x - 38, 936, x + 38, 1004))


def load_lib():
    lib = {}
    for name in os.listdir(LIB):
        if name.endswith(".png"):
            lib[name[:-4]] = _feat(Image.open(os.path.join(LIB, name)))
    return lib


def match(lib, feat):
    best = (1e9, None)
    for name, f in lib.items():
        d = float(np.mean(np.abs(f - feat)))
        if d < best[0]:
            best = (d, name)
    return best


def read_panel():
    p = call("bg_shot", {"region": PANEL_NAME})
    texts = [t["text"] for t in p.get("texts", []) if t["score"] > 0.6]
    name, trait, yuanli = None, None, None
    for t in texts:
        cjk = re.sub(r"[^一-鿿]", "", t)
        if "|" in t or "前排" in t or "后排" in t:
            trait = t
        elif name is None and len(cjk) >= 2 and cjk not in ("明星精灵", "等级"):
            name = cjk
        elif name and yuanli is None and 1 <= len(cjk) <= 2:
            yuanli = cjk
    return name, trait, yuanli


def page(lib, info, learn=True):
    """读当前这一页：返回 [(名字, 等级, x)]。"""
    r = call("bg_shot", {"region": LEVEL_REGION})
    shot = Image.open(r["screenshot"])
    cards = []
    for t in r.get("texts", []):
        if "等级" not in t["text"] or not (420 <= t["x"] <= 1700):
            continue
        level = re.sub(r"\D", "", t["text"]) or "?"
        x = t["x"]
        feat = _feat(_crop(shot, x))
        dist, name = match(lib, feat)
        if dist > MATCH_MAX and learn:
            call("tap", {"x": x, "y": CARD_Y, "wait": 0.5})
            name, trait, yuanli = read_panel()
            if name:
                _crop(shot, x).save(os.path.join(LIB, f"{name}.png"))
                lib[name] = feat
                info[name] = {"trait": trait, "yuanli": yuanli}
            else:
                name = "?"
        cards.append((name, level, x))
    return cards


def scroll_pages(direction):
    call("scroll", {"amount": NOTCH_PER_PAGE * direction, "x": 1100, "y": CARD_Y, "wait": 0.9})


def read_all():
    lib = load_lib()
    info_path = os.path.join(LIB, "info.json")
    info = json.load(open(info_path, encoding="utf-8")) if os.path.exists(info_path) else {}
    call("scroll", {"amount": 400, "x": 1100, "y": CARD_Y, "wait": 1.0})   # 回到最左
    seen, order = set(), []
    for pg in range(12):
        cards = page(lib, info)
        new = [c for c in cards if c[0] not in seen]
        for c in new:
            seen.add(c[0])
            order.append((pg, *c))
        if not new:
            break
        scroll_pages(-1)
    json.dump(info, open(info_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump({n: pg for pg, n, _, _ in order}, open(os.path.join(LIB, "roster.json"), "w", encoding="utf-8"), ensure_ascii=False)
    return order, info


STATE = os.path.join(LIB, "state.json")
ROSTER = os.path.join(LIB, "roster.json")


def _roster():
    return json.load(open(ROSTER, encoding="utf-8")) if os.path.exists(ROSTER) else {}


def where_now(lib, cards=None):
    """按当前可见的头像推算替补栏现在在第几页。"""
    roster = _roster()
    cards = cards if cards is not None else page(lib, {}, learn=False)
    pages = [roster[n] for n, _, _ in cards if n in roster]
    return max(set(pages), key=pages.count) if pages else 0, cards


def find(name):
    """翻到这只精灵并点开：先看当前页，再按 roster 直接跳到它所在页（不回首页）。"""
    lib = load_lib()
    cur, cards = where_now(lib)
    target = _roster().get(name, cur)
    tried = set()
    for pg in [cur, target, target - 1, target + 1]:
        if pg < 0 or pg in tried:
            continue
        if pg != cur:
            call("scroll", {"amount": NOTCH_PER_PAGE * (cur - pg), "x": 1100, "y": CARD_Y, "wait": 0.9})
            cur = pg
            cards = page(lib, {}, learn=False)
        tried.add(pg)
        for n, level, x in cards:
            if n == name:
                call("tap", {"x": x, "y": CARD_Y, "wait": 0.5})
                return x
    return None


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "find":
        print(find(sys.argv[2]))
    else:
        order, info = read_all()
        for pg, name, level, x in order:
            extra = info.get(name, {})
            print(f"第{pg + 1}页 {name} Lv{level} @{x} {extra.get('yuanli') or ''} {extra.get('trait') or ''}")
