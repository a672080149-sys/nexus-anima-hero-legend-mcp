"""game.py 的简洁输出版：python -X utf8 g.py <命令> ...（只打印关键字段）"""
import json, subprocess, sys
r = subprocess.run([sys.executable, "-X", "utf8", "game.py", *sys.argv[1:]], capture_output=True, text=True, encoding="utf-8")
t = r.stdout
try:
    d = json.loads(t[:t.rindex("}") + 1])
except Exception:
    print(t, r.stderr[-800:]); sys.exit()
out = [f"[{d.get('page','')}] 回合{d.get('round','')} 币{d.get('coins','')} 命{d.get('lives','')} 阵{d.get('deployed','')}"]
for k in ("ok", "bought", "failed", "done", "picked", "error", "item", "spirit", "check", "unequipped", "summary", "star_road"):
    if d.get(k) not in (None, [], ""):
        out.append(f"{k}: {d[k]}")
for c in d.get("cards", []):
    out.append(f"  卡{c['i']} {c['name']}（{c['price']}）{c['desc']}")
for o in d.get("options", []):
    out.append(f"  选{o['i']} {o['name']} [{o.get('tag') or ''}] {o.get('desc') or o.get('info')} {'🏅' if o.get('medal') else ''}")
if d.get("synergies"):
    out.append("  羁绊 " + " ".join(f"{s['name']}{s['tiers']}" for s in d["synergies"]))
if d.get("items"):
    it = d["items"]
    out.append("  道具 " + (" ".join(f"{i['slot']}:{i['name']}" if isinstance(i, dict) else str(i) for i in it) if isinstance(it, list) else str(it)))
if d.get("texts"):
    out.append("  " + " | ".join(d["texts"][:15]))
print("\n".join(out))
