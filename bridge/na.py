"""命令行：python -X utf8 na.py <route> [k=v ...]，look 输出文字化画面。"""
import json
import sys

from client import call, look_text

route = sys.argv[1] if len(sys.argv) > 1 else "status"
body = {}
for arg in sys.argv[2:]:
    k, _, v = arg.partition("=")
    try:
        body[k] = json.loads(v)
    except ValueError:
        body[k] = v
if route == "look":
    res = call("shot", body)
    print(res.get("error") or look_text(res))
    print("[截图]", res.get("screenshot"))
else:
    print(json.dumps(call(route, body), ensure_ascii=False, indent=1))
