"""英雄传奇高层接口：一次后台截图 + OCR → 结构化状态；常用操作封装成一步。

不需要看截图：state() 返回页面类型和每张卡的名字/说明/价格/坐标，操作函数按名字或序号来。
命令行：python -X utf8 game.py state | buy 名字 | pick 名字 | reroll 序号 | deploy 名字... | fight | leave
"""
import json
import re
import sys
import time

from client import call

# ---------- 想法日志（录像用） ----------

def note(text, kind="think"):
    """把想法/操作写进当前录像的 notes.log（时间戳 = 录像里的秒数）。kind: think 想法 / act 操作 / state 局面。"""
    import os
    runs = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runs")
    try:
        cur = json.load(open(os.path.join(runs, "current.json"), encoding="utf-8"))
        rec = json.load(open(os.path.join(cur["dir"], "rec.json")))
        if os.path.exists(os.path.join(cur["dir"], "done")):
            return None
        t = round(time.time() - rec["start"], 1)
    except Exception:
        return None
    line = json.dumps({"t": t, "kind": kind, "text": text}, ensure_ascii=False)
    open(os.path.join(cur["dir"], "notes.jsonl"), "a", encoding="utf-8").write(line + chr(10))
    return t


# ---------- 读屏 ----------

def _shot(region=None, scale=1):
    body = {"region": region, "scale": scale} if region else {}
    r = call("bg_shot", body)
    if "error" in r:
        raise RuntimeError(r["error"])
    return [t for t in r.get("texts", []) if t["score"] >= 0.5]


def _num(text):
    m = re.search(r"\d+", text or "")
    return int(m.group()) if m else None


def _columns(texts, centers, y1, y2):
    """把 y1..y2 之间的文字按最近的列中心分组，每组按 y 排序。"""
    cols = [[] for _ in centers]
    for t in texts:
        if y1 <= t["y"] <= y2:
            i = min(range(len(centers)), key=lambda k: abs(centers[k] - t["x"]))
            if abs(centers[i] - t["x"]) < 230:
                cols[i].append(t)
    return [sorted(c, key=lambda t: (t["y"], t["x"])) for c in cols]


def _join(items):
    return "".join(t["text"] for t in items)


SHOP_X = [673, 987, 1300, 1614]
TWIST_X = [550, 960, 1370]
STAR_X = [517, 960, 1403]
PREMIUM_X = [613, 992, 1340]
PREMIUM_X4 = [433, 781, 1149, 1512]


def _medals():
    """明星精灵选择卡左上角的奖牌：橙色=没通关过，灰色=已通关。看最近一次后台截图的像素。"""
    import os
    from PIL import Image
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots", "bg.png")
    img = Image.open(path).convert("HSV")
    out = []
    for cx in STAR_X:
        x, y = cx - 163, 352
        px = [img.getpixel((x + dx, y + dy)) for dx in range(-10, 11, 2) for dy in range(-10, 11, 2)]
        orange = sum(1 for h, s, v in px if 10 <= h <= 40 and s > 120 and v > 150)
        out.append(orange >= 8)
    return out


def _hud(texts):
    out = {}
    for t in texts:
        s = t["text"].replace(" ", "")
        m = re.match(r"M?(\d+)/(\d+)$", s)
        if m and 1650 < t["x"] < 1800 and 100 < t["y"] < 160:
            out["round"] = f"{m.group(1)}/{m.group(2)}"
    return out


def _prices(cards, region, centers):
    """价格数字小，单独截一条再 OCR，按列对上。"""
    nums = [t for t in _shot(region, 2) if _num(t["text"]) is not None]
    for c in cards:
        near = [t for t in nums if abs(t["x"] - c["x"]) < 120]
        if near:
            c["price"] = _num(near[0]["text"])
    return cards


def _lives():
    t = _shot([1810, 105, 1900, 150], 3)
    nums = [_num(x["text"]) for x in t if _num(x["text"]) is not None]
    return nums[-1] if nums else None


def _synergies(texts):
    """左侧栏：明星精灵、元理名 + 档位。"""
    left = sorted([t for t in texts if t["x"] < 260 and 90 < t["y"] < 700], key=lambda t: t["y"])
    stars, syn = [], []
    for i, t in enumerate(left):
        s = t["text"]
        if s == "明星精灵" and i > 0:
            stars.append(left[i - 1]["text"])
        elif re.fullmatch(r"[一-鿿]{2}", s) and s not in stars:
            nxt = left[i + 1]["text"] if i + 1 < len(left) else ""
            if re.search(r"\d", nxt):
                syn.append({"name": s, "tiers": nxt.replace("1", "/").strip("/") if "/" not in nxt else nxt})
    return stars, syn


def state(lives=True):
    texts = _shot()
    alltext = " ".join(t["text"] for t in texts)
    st = {"page": "unknown"}
    st.update(_hud(texts))

    if "请选择明星精灵" in alltext:
        st["page"] = "star_select"
        cols = _columns(texts, STAR_X, 560, 720)
        medals = _medals()
        st["options"] = [{"i": i, "name": c[0]["text"] if c else None, "info": _join(c[1:]), "x": STAR_X[i],
                          "medal": medals[i]} for i, c in enumerate(cols)]
        st["note"] = "medal=True 是左上角有奖牌（没当明星通关过，优先选它拿成就）"
    elif "情节转折" in alltext:
        st["page"] = "plot_twist"
        cols = _columns(texts, TWIST_X, 430, 760)
        st["options"] = []
        for i, c in enumerate(cols):
            name = c[0]["text"] if c else None
            tag = next((t["text"] for t in c if t["y"] > 720), None)
            desc = _join([t for t in c[1:] if t["y"] <= 720])
            st["options"].append({"i": i, "name": name, "desc": desc, "tag": tag, "x": TWIST_X[i]})
        st["note"] = "每张卡可免费刷新一次（reroll 序号）"
    elif "专属高端定制" in alltext:
        st["page"] = "premium_shop"
        # 卡片 3 张和 4 张位置不同；买掉几张后剩下的少了，不能数个数——看剩下价格的位置更像哪种排法
        xs = [t["x"] for t in _shot([200, 275, 1750, 315], 2) if _num(t["text"]) is not None]
        def fit(layout):
            return sum(min(abs(x - c) for c in layout) for x in xs) if xs else 0
        centers = PREMIUM_X4 if xs and fit(PREMIUM_X4) < fit(PREMIUM_X) else PREMIUM_X
        st["cards"] = _prices(_cards(texts, centers, 100, 250, 280, 310), [200, 275, 1750, 315], centers)
        st["coins"] = next((_num(t["text"]) for t in texts if 1650 < t["x"] < 1780 and 360 < t["y"] < 410), None)
    elif sum(t["text"].count("%") for t in texts if 1380 < t["x"] < 1650 and 280 < t["y"] < 310) >= 2:
        st["page"] = "shop"
        st["cards"] = _prices(_cards(texts, SHOP_X, 55, 160, 210, 245), [500, 205, 1750, 250], SHOP_X)
        coin = [t for t in texts if 1640 < t["x"] < 1720 and 280 < t["y"] < 310]
        st["coins"] = _num(coin[0]["text"]) if coin else None
        odds = [t["text"] for t in texts if "%" in t["text"] and 280 < t["y"] < 310]
        st["odds"] = " ".join(odds)
    elif "快捷施放心象技能" in alltext:
        st["page"] = "battle"
        timer = [t["text"] for t in texts if t["y"] < 45 and 900 < t["x"] < 1020]
        st["timer"] = timer[0] if timer else None
    elif "开始对决" in alltext or any(re.fullmatch(r"\d+/\d+", t["text"]) and t["x"] > 1760 and t["y"] > 1020 for t in texts):
        st["page"] = "deploy"
        top = [t["text"] for t in texts if t["y"] < 50 and 900 < t["x"] < 1060]
        if top:
            s = top[0]
            st["deployed"] = s if "/" in s else (s[0] + "/" + s[-1] if len(s) == 3 else s)
        coin = [t for t in texts if 1700 < t["x"] < 1800 and 830 < t["y"] < 870]
        st["coins"] = _num(coin[0]["text"]) if coin else None
        st["stars"], st["synergies"] = _synergies(texts)
        st["bench_levels"] = [t["text"] for t in texts if "等级" in t["text"] and t["y"] > 1010]
        st["items"] = "左下道具栏有东西" if any(t["text"] in ("X", "×") and t["x"] < 200 and t["y"] > 800 for t in texts) else None
    else:
        st["texts"] = [f"{t['text']}@{t['x']},{t['y']}" for t in texts if "UID" not in t["text"] and "CNCB" not in t["text"]][:60]
    if lives and st["page"] == "deploy":
        st["lives"] = _lives()
    return st


def _cjk(s):
    return re.sub(r"[^一-鿿]", "", s or "")


def _norm(s):
    """卡名归一：只留汉字，去掉 OCR 把 II/III 认成的「川」「儿」。"""
    return re.sub(r"[川儿]$", "", _cjk(s))


def _cards(texts, centers, y_name, y_desc_end, y_price1, y_price2):
    cols = _columns(texts, centers, y_name - 25, y_price2)
    cards = []
    for i, c in enumerate(cols):
        if not c:
            continue
        # 卡名 = 标题行里第一个有两个以上汉字的文字（图标常被认成 G/C/1 之类，跳过）
        title = [t for t in c if t["y"] <= y_name + 22 and len(_cjk(t["text"])) >= 2]
        rest = [t for t in c if t not in title and t["y"] < y_desc_end and len(_cjk(t["text"])) >= 1]
        if title:
            name = title[0]["text"]
        else:   # 标题和说明被 OCR 连成一行：取到「我方/使一只/获得/所有/若」之前
            whole = _join(rest)
            m = re.match(r"(.+?)(我方|使一只|获得|所有|若|随机|每|下一轮)", whole)
            name = m.group(1) if m else whole[:6]
            rest = [{"text": whole[len(name):]}]
        desc = _join(rest)
        price = next((_num(t["text"]) for t in c if y_price1 <= t["y"] <= y_price2 and _num(t["text"]) is not None), None)
        name = name.replace("！", " I").replace("!", " I").replace("|", " I").replace("一", " I") if not _cjk(name[-1:]) or name[-1:] in "！一" else name
        cards.append({"i": i, "name": name.strip(), "desc": desc, "price": price, "x": centers[i]})
    return cards


# ---------- 操作 ----------

def _tap(x, y, wait=0.8):
    call("tap", {"x": x, "y": y, "wait": wait})


def _tier(s):
    """卡名末尾的档位：III / II / I（OCR 会把 III 认成「川」、II 认成「儿」、I 认成 1|！一）。"""
    s = (s or "").strip()
    if s.endswith(("III", "川", "Ⅲ")):
        return "III"
    if s.endswith(("II", "儿", "Ⅱ")):
        return "II"
    if s.endswith(("I", "1", "|", "！", "!", "一", "Ⅰ")):
        return "I"
    return None


def _find_card(cards, key, used=()):
    cards = [c for c in cards if c["i"] not in used]
    if isinstance(key, int) or str(key).isdigit():
        return next((c for c in cards if c["i"] == int(key)), None)
    k = _norm(key)
    hits = [c for c in cards if k and k in _norm(c["name"])] or            [c for c in cards if k and k in _norm(c.get("desc", ""))[:len(k) + 2]]
    want = _tier(key)
    if want:
        same = [c for c in hits if _tier(c["name"]) == want]
        hits = same or hits
    return hits[0] if hits else None


def buy(*keys):
    """商店/专属高端定制买卡，按名字片段或序号。买完逐张核对：卡还在原位 = 没买成（钱不够等）。
    返回 ok=False 时别离开商店，先看 failed。"""
    st = state(lives=False)
    if st["page"] not in ("shop", "premium_shop"):
        return {"ok": False, "error": f"不在商店（{st['page']}）"}
    # 补给品（左侧战利品光球）先捡：里面常有演技币，后捡的话这轮商店用不上（用户提醒）
    if pickup():
        st = state(lives=False)
    y = 227 if st["page"] == "shop" else 295
    done, failed, targets = [], [], []
    used = set()
    for k in keys:
        c = _find_card(st["cards"], k, used)
        if not c:
            failed.append(f"{k}: 没找到这张卡")
            continue
        _tap(c["x"], y, 1.0)
        used.add(c["i"])
        targets.append(c)
    after = state(lives=False)
    for c in targets:
        still = next((a for a in after.get("cards", []) if a["x"] == c["x"] and _norm(a["name"]) == _norm(c["name"])), None)
        (failed if still else done).append(f"{c['name']}（{c['price']}）" + ("：点了但卡还在，可能钱不够" if still else ""))
    after.update({"ok": not failed, "bought": done, "failed": failed})
    note("买了：" + "、".join(done) + ("；没买成：" + "、".join(failed) if failed else ""), "act")
    return after


def pick(key):
    """情节转折 / 明星精灵：选一张并确认。"""
    st = state(lives=False)
    if st["page"] not in ("plot_twist", "star_select"):
        return {"error": f"不在选择页（{st['page']}）"}
    opt = _find_card([{"i": o["i"], "name": o["name"] or ""} for o in st["options"]], key)
    if not opt:
        return {"error": f"没有「{key}」", "options": st["options"]}
    x = st["options"][opt["i"]]["x"]
    _tap(x, 600 if st["page"] == "plot_twist" else 500, 0.8)
    call("tap_text", {"text": "确认选择", "wait": 2})
    out = state()
    out["picked"] = opt["name"]
    note(f"选了「{opt['name']}」", "act")
    return out


def reroll(i):
    """情节转折第 i 张（0 起）免费刷新一次。"""
    _tap(TWIST_X[int(i)] - 3, 815, 1.2)
    return state(lives=False)


def leave():
    """离开专属高端定制 / 收起商店，回到编队页。离开专属商店前先确认 buy 的 ok=True（离开后就买不到了）。"""
    st = state(lives=False)
    if st["page"] == "premium_shop":
        call("tap_text", {"text": "确认离开", "wait": 1.5})
        after = state(lives=False)
        if after["page"] == "deploy":          # 普通商店有时是收起的：点右下购物袋打开，别漏买
            _tap(1740, 810, 1.2)
            after = state(lives=False)
            if after["page"] == "shop":
                after["note"] = "离开专属后普通商店是收起的，已打开"
                return after
        return after
    elif st["page"] == "shop":
        _tap(1726, 818, 1.0)
    return state()


def deploy(*names):
    from deploy import deploy as _dep
    res = [_dep(n) for n in names]
    _tap(425, 982, 0.6)   # 清除筛选
    return {"done": res, **state()}


HERO_SLOTS = {"r1c1": (1530, 255), "r1c2": (1645, 255), "r1c3": (1760, 255),
              "r2c1": (1530, 390), "r2c2": (1645, 390), "r2c3": (1760, 390)}


def heroes(*cells):
    """上心象（快捷编队开着时点列表就直接上）。默认用户定的三个：第一排第一（珠理）、第一排第三（美丽）、第二排第一（琪亚娜）。"""
    cells = cells or ("r1c1", "r1c3", "r2c1")
    t = [x["text"] for x in _shot([0, 990, 400, 1040])]
    if len([x for x in t if x.isdigit()]) >= 3:
        return {"ok": True, "note": "心象已经满了"}
    _tap(90, 982, 1.0)
    for c in cells:
        _tap(*HERO_SLOTS[c], 0.8)
    _tap(1100, 900, 0.6)
    t = [x["text"] for x in _shot([0, 990, 400, 1040])]
    note("心象上了：珠理、美丽双马尾、琪亚娜（固定三人）", "act")
    return {"ok": len([x for x in t if x.isdigit()]) >= 3, "levels": t}


def use_item(x, y):
    """把左上道具栏第一件拖到棋盘 (x,y)（精灵模型的身体/脚下地格，别和敌人重叠）。"""
    _tap(157, 840, 0.8)
    call("drag", {"x1": 86, "y1": 123, "x2": x, "y2": y, "duration": 0.8, "wait": 1.0})
    _tap(1100, 900, 0.4)
    return state(lives=False)


ITEM_SLOTS = [(86, 123), (173, 123), (86, 210), (173, 210), (86, 296), (173, 296), (86, 383), (173, 383)]


def items():
    """打开左上道具栏，读每一格的名字和说明。道具栏里装备过的护符也一直在（带持有者小头像、亮边），
    格子顺序不变；左下按钮上的数字 = 还没装备/使用的件数。"""
    _open_items()
    out = []
    for i, (x, y) in enumerate(ITEM_SLOTS):
        _tap(x, y, 0.5)
        t = [x["text"] for x in _shot([230, 60, 1000, 420])]
        if not t:
            break
        cjk = [w for w in t if re.search(r"[一-鿿]{2}", w)]
        if not cjk:
            break
        out.append({"slot": i, "name": cjk[0], "info": " ".join(cjk[1:6])})
    left = [x["text"] for x in _shot([120, 800, 240, 880], 3) if x["text"].isdigit()]
    return {"items": out, "unequipped": int(left[0]) if left else 0}


def _open_items():
    t = [x["text"] for x in _shot([100, 800, 240, 880], 3)]
    if any(k in t for k in ("X", "×", "x")):
        return True
    # 道具栏关着：左下骰子图标旁有数字/图标才点（空着时那个位置点下去会点到心象）
    _tap(157, 840, 0.8)
    t = [x["text"] for x in _shot([100, 800, 240, 880], 3)]
    if not any(k in t for k in ("X", "×", "x")):
        _tap(1100, 900, 0.4)      # 没打开道具栏（可能误开了别的面板），关掉
        return False
    return True


def equip(slot, x, y):
    """道具栏第 slot 格（0 起）拖到棋盘 (x,y) 的精灵身上。护符/消耗品/指定升级都行；已装备的护符再拖一次就是换人。
    目标点对准精灵身体中部（血条下方约 60px），别和敌人重叠。"""
    _open_items()
    sx, sy = ITEM_SLOTS[int(slot)]
    call("drag", {"x1": sx, "y1": sy, "x2": int(x), "y2": int(y), "duration": 1.0, "wait": 1.0})
    left = [t["text"] for t in _shot([120, 800, 240, 880], 3) if t["text"].isdigit()]
    return {"unequipped": int(left[0]) if left else 0}


def fight(timeout=240):
    """开始对决并等到下一个要决定的页面（商店/情节转折/明星/结算），返回状态。"""
    st = state(lives=False)
    if st["page"] == "shop":
        _tap(1726, 818, 1.0)
        st = state(lives=False)
    if st["page"] != "deploy" or "开始对决" not in json.dumps(st, ensure_ascii=False) and st.get("deployed_full") is False:
        return {"error": f"不在编队页（{st['page']}）", **st}
    pickup()
    note(f"开打（{st.get('round', '')}）", "act")
    _tap(1812, 1030, 2)
    # 还有没捡的战利品时会弹「现在开始对决吗？」：先返回捡，再开
    t = " ".join(x["text"] for x in _shot([500, 300, 1420, 760]))
    if "现在开始对决" in t:
        call("tap_text", {"text": "返回", "wait": 0.8})
        pickup(force=True)
        _tap(1812, 1030, 2)
        t = " ".join(x["text"] for x in _shot([500, 300, 1420, 760]))
        if "现在开始对决" in t:
            call("tap_text", {"text": "确认", "wait": 2})
    return wait_decision(timeout)


def pickup(force=False):
    """捡左边场上的战利品（紫色光球，在左侧地格上）。点开后变成金币，开打时自动收。"""
    import os
    from PIL import Image
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots", "bg.png")
    call("bg_shot", {"ocr": False})
    img = Image.open(path).convert("HSV")
    hits = []
    for y in range(520, 650, 6):          # 战利品固定掉在左边这格（颜色会变：紫/橙）
        for x in range(290, 420, 6):
            h, sat, v = img.getpixel((x, y))
            if sat > 140 and v > 200:
                hits.append((x, y))
    hits = hits if len(hits) >= 15 else []
    if hits:
        x = sum(p[0] for p in hits) // len(hits)
        y = sum(p[1] for p in hits) // len(hits)
        _tap(x, y, 1.2)
        return (x, y)
    if force:
        _tap(355, 578, 1.2)
    return None


def wait_decision(timeout=240):
    st = _wait(timeout)
    res = " ".join(st.get("texts", [])) if st["page"] == "unknown" else st["page"]
    note(f"战斗结束 → {res[:80]}", "state")
    return st


def _wait(timeout=240):
    """等战斗打完、出现下一个要决定的页面。必须先看到战斗中，免得开场过渡时误判。"""
    t0, seen_battle = time.time(), False
    st = {}
    while time.time() - t0 < timeout:
        st = state(lives=False)
        if st["page"] == "battle":
            seen_battle = True
        elif st["page"] == "unknown":
            tx = " ".join(st.get("texts", []))
            if any(k in tx for k in ("结算离开", "继续挑战", "挑战成功", "挑战失败", "点击任意")):
                break
            if any(k in tx for k in ("对决失败", "对决胜利", "胜利", "失败")):
                seen_battle = True      # 过场画面，继续等下一个页面
        elif seen_battle or time.time() - t0 > 25:
            break
        time.sleep(3)
    if st["page"] == "deploy":
        st["lives"] = _lives()
    return st


# ---------- 开局 / 结算 ----------

def start_run():
    """英雄传奇首页 → 开始挑战 → 常规拍摄模式 开始挑战 → 停在明星精灵选择。"""
    t = " ".join(x["text"] for x in _shot())
    if "开始挑战" not in t:
        return {"ok": False, "error": "不在英雄传奇首页", "texts": t[:200]}
    call("tap_text", {"text": "开始挑战", "wait": 2.5})
    _tap(1761, 998, 4)
    st = state(lives=False)
    note("开局", "act")
    return st


def settle(go_on=False):
    """挑战成功页：go_on=False 结算离开并一路点回首页；True 继续挑战。用户偏好：常规十二轮打完后选继续挑战。"""
    if go_on:
        call("tap_text", {"text": "继续挑战", "wait": 2})
        note("选择继续挑战", "act")
        return state()
    note("结算离开", "act")
    call("tap_text", {"text": "结算离开", "index": 1, "wait": 4})
    summary = []
    for _ in range(8):
        tx = [x["text"] for x in _shot()]
        j = " ".join(tx)
        if "开始挑战" in j:
            break
        summary += [x for x in tx if any(k in x for k in ("场次", "晋升", "获得", "挑战"))]
        if "退出" in tx:
            call("tap_text", {"text": "退出", "wait": 3})
        else:
            _tap(960, 1000, 3)
    star = re.search(r"(\d+)/112", j)
    return {"summary": summary, "star_road": star.group(0) if star else None}


# ---------- 棋盘定位 ----------
BOARD_CACHE = __import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)), "shots", "board.json")
BODY_DX, BODY_DY = 50, 62     # 血条左边的等级数字 → 精灵身体中部


def _panel_name():
    t = _shot([1480, 140, 1900, 180])
    names = [_cjk(x["text"]) for x in t if len(_cjk(x["text"])) >= 2]
    return names[0] if names else None


def _ally_bars():
    """我方单位的绿色血条位置（敌人是红色）。返回 [(血条中心x, 血条y)]，1920x1080 坐标。"""
    import os
    import numpy as np
    from PIL import Image
    call("bg_shot", {"ocr": False})
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots", "bg.png")
    hsv = np.asarray(Image.open(path).convert("HSV").crop((380, 80, 1620, 880)))
    h, sat, v = hsv[..., 0].astype(int), hsv[..., 1].astype(int), hsv[..., 2].astype(int)
    green = (h > 60) & (h < 110) & (sat > 110) & (v > 150)
    bars = []
    for y in range(green.shape[0]):
        row = green[y]
        if row.sum() < 30:
            continue
        x = 0
        while x < len(row):
            if row[x]:
                x2 = x
                while x2 < len(row) and row[x2]:
                    x2 += 1
                if 30 <= x2 - x <= 120:
                    bars.append((x + x2) / 2 + 380 if False else ((x + x2) / 2 + 380, y + 80))
                x = x2
            x += 1
    merged = []
    for cx, y in bars:
        m = next((m for m in merged if abs(m[0] - cx) < 40 and abs(m[1] - y) < 14), None)
        if m:
            m[2] += 1
        else:
            merged.append([cx, y, 1])
    return [(int(cx), int(y)) for cx, y, n in merged if n >= 2]


BAR_TO_BODY = 70


def board_scan():
    """编队页：找我方单位（绿色血条），点身体读右侧面板名字。返回 {名字: [x, y]}（只含我方）。"""
    units = {}
    for cx, y in sorted(_ally_bars(), key=lambda p: (p[1], p[0])):
        x, yy = cx, y + BAR_TO_BODY
        _tap(x, yy, 0.45)
        name = _panel_name()
        if name and name not in units:
            units[name] = [x, yy]
    _tap(1100, 900, 0.3)
    json.dump(units, open(BOARD_CACHE, "w", encoding="utf-8"), ensure_ascii=False)
    return units


def locate(name):
    """精灵在棋盘上的点（身体中部）。先用缓存并点一下核对，对不上就重新扫。"""
    import os
    units = json.load(open(BOARD_CACHE, encoding="utf-8")) if os.path.exists(BOARD_CACHE) else {}
    if name in units:
        x, y = units[name]
        _tap(x, y, 0.45)
        ok = _panel_name() == name
        _tap(1100, 900, 0.3)
        if ok:
            return units[name]
    units = board_scan()
    return units.get(name)


def equip_to(item, spirit, nth=0):
    """把道具栏里叫 item 的道具（护符/消耗品/指定升级）给棋盘上的 spirit。
    同名有多件时用第一件（新拿到的排在前面）；已装备的护符再给别人就是换人。"""
    pos = locate(spirit)
    if not pos:
        return {"ok": False, "error": f"棋盘上找不到「{spirit}」（没上阵？）"}
    inv = items()
    hits = [i for i in inv["items"] if _norm(item) in _norm(i["name"])]
    hit = hits[int(nth)] if len(hits) > int(nth) else None   # 同名多件：nth 选第几件（0 起）
    if not hit:
        return {"ok": False, "error": f"道具栏里没有「{item}」", "items": [i["name"] for i in inv["items"]]}
    before = inv["unequipped"]
    res = equip(hit["slot"], pos[0], pos[1])
    _tap(pos[0], pos[1], 0.5)
    holder = _panel_name()
    _tap(1100, 900, 0.3)
    return {"ok": True, "item": hit["name"], "spirit": spirit, "at": pos, "unequipped": f"{before}→{res['unequipped']}",
            "check": f"点目标处面板显示：{holder}"}


if __name__ == "__main__":
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else "state"), sys.argv[2:]
    fn = {"state": state, "buy": buy, "pick": pick, "reroll": reroll, "leave": leave, "deploy": deploy,
          "fight": fight, "use_item": use_item, "wait": wait_decision, "items": items, "equip": equip, "board": board_scan,
          "locate": locate, "equip_to": equip_to, "note": note, "heroes": heroes, "start_run": start_run, "settle": settle}[cmd]
    if cmd in ("use_item", "equip"):
        args = [int(a) for a in args]
    t0 = time.time()
    print(json.dumps(fn(*args), ensure_ascii=False, indent=1))
    print(f"[{time.time() - t0:.1f}s]")
