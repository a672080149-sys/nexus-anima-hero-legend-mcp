# 因缘精灵 · 英雄传奇 MCP（Honkai: Nexus Anima Hero Legend MCP）

让 AI 助手通过 [MCP](https://modelcontextprotocol.io) 玩《崩坏：因缘精灵》的**英雄传奇**模式（拍电影题材的肉鸽自走棋）。

小克（Claude）用它在三测「幸福测试」里连打了五局，五局全部通关：选明星精灵、编队上阵、逛商店买升级卡、选情节转折、装护符、开打，全部由 AI 自己操作，每一步还会把想法写进日志，方便做成视频。

> 这是爱好者做的非官方工具，与米哈游无关。仓库里**没有**任何游戏文件；只是在你自己的电脑上截图、识字、模拟鼠标键盘。游戏还在测试期，界面和数值随时会变。

---

## 原理

```
MCP 客户端（Claude Code / Claude Desktop 等）
   │  stdio
   ▼
bridge/mcp_server.py      普通权限（uv 临时环境：mcp<2 + pillow + pywin32）
   │  HTTP 127.0.0.1:47831 + 每次启动随机生成的 token
   ▼
bridge/server.py          管理员权限（游戏是管理员进程，普通权限发的输入会被系统拦掉）
   ├─ 截图：PrintWindow 后台截图（不抢焦点）
   ├─ 识字：RapidOCR（本地，不联网）
   └─ 输入：SendInput 鼠标键盘（会占用鼠标）
   ▼
游戏窗口「崩坏：因缘精灵」（任意分辨率，坐标统一按 1920x1080 换算）
```

- **尽量不用截图**：`game.py` 把每个页面识别成结构化数据（页面类型、回合、挑战生命、演技币、商店每张卡的名字/说明/价格、情节转折选项、明星精灵是否有「未通关」奖牌、元理档位……），一次 1～2 秒。AI 平时只看文字，又快又省 token。
- **高层操作**：按名字买卡（买完逐张核对，漏买会报错）、按名字选情节转折、用筛选搜索上阵、按名字把道具拖给棋盘上的精灵（按绿色血条找我方单位、点开面板核对名字）、开打并等到下一个决策点、结算。
- 后台点击（PostMessage）游戏不认，所以输入是前台的，运行时会占用鼠标。

## 安装

1. Windows + 游戏客户端，Python 3.10+：`pip install -r requirements.txt`
2. 装 [uv](https://docs.astral.sh/uv/)（MCP 那一层用 uv 临时环境跑）。
3. 打开游戏，双击 `bridge/start_server.bat`，UAC 点「是」。（Python 不在 PATH 上时，设环境变量 `NA_PYTHON` 指向 python.exe。）
4. 在本仓库目录打开 Claude Code，会读取 `.mcp.json` 加载 `nexus-anima`。

命令行也能直接用：`python -X utf8 bridge/g.py state`、`g.py buy 全员 对赌`、`g.py fight` ……

## 工具

| 工具 | 作用 |
|---|---|
| `hl_state` | 读当前页面，返回结构化状态 |
| `hl_start_run` / `hl_settle` | 从英雄传奇首页开局（常规拍摄）/ 挑战成功后结算或继续挑战 |
| `hl_pick` / `hl_reroll` | 选明星精灵、情节转折；情节转折每张卡可免费刷新一次 |
| `hl_buy` / `hl_leave` | 商店、专属高端定制按名字买卡；离开商店 |
| `hl_deploy` / `hl_heroes` | 按名字上阵精灵；上心象 |
| `hl_items` / `hl_equip_to` / `hl_board` | 读道具栏；把护符/消耗品/印记给指定精灵；扫描棋盘 |
| `hl_fight` | 开打（先捡战利品），等到下一个决策页面 |
| `hl_note` | 把想法写进录像的思考日志 |
| `na_look` / `na_shot` / `na_tap` / `na_drag` / `na_key` … | 底层：OCR 看屏、截图、点击、拖动、按键 |
| `na_kb` / `na_kb_file` | 查知识库 |

## 知识库

`knowledge/`：英雄传奇规则（局外系统、一局流程、商店、情节转折、专属高端定制、秘宝/竞荣护符）、18 个元理、精灵图鉴、心象技能、明星精灵、道具。来自三测时期的 B 站视频和实际游玩，标了「推测」「待核实」的地方不一定准。

## 录屏（可选）

`bridge/rec.py start <局名>` / `stop`：ffmpeg ddagrab 录主屏 + WASAPI 回环录声音（需要 ffmpeg 7+，设 `NA_FFMPEG`），同时 `hl_note` 写的想法带录像时间戳，存到 `runs/<局名>/`，方便剪视频。

## 许可

MIT
