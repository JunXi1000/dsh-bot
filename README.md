# dsh-bot

一个跑在云服务器上的 QQ 机器人，配一套 Windows 本地控制台。

两条线：

- **`panel/`** — Windows 本机单页控制台。自己拉起 SSH 隧道（带看门狗，掉线自动重建）、转发面板/WebUI/远程桌面端口、实时拉服务器指标和日志、反向代理 SnowLuma 的 WebUI 以便嵌进 iframe。
- **`plugin_src/astrbot_plugin_yueying_kit/`** — AstrBot 插件。把 QQ **收藏表情**当原生表情发出去（不是发图片），顺手加一批"机器人自己动手"的能力。
- **`deploy/`** — 从空服务器到机器人上线的分步脚本，按编号执行。

## 链路

```
Linux QQ (无头 X11)
      │ 注入
SnowLuma 协议端  ── OneBot v11 ──▶  AstrBot  ──▶  LLM
      │                  (反向 WS)      │
      │                                  └── 插件: yueying_kit
      └── HTTP API (127.0.0.1:3000) ──────┘

Windows 本机 ── SSH 隧道 ──▶ 服务器
   panel.py 托管 ssh 进程 + 端口转发 + 看门狗
```

## 面板

```
python panel/panel.py
```

启动前需要 `panel/config.json`（不随仓库提供，见 `examples/`）。

它做的事：

1. 自己拉起 `ssh -N -L ...`，不依赖外部终端窗口
2. 每 15 秒巡检四个转发端口，掉线自动重建，退避 15/30/60/120 秒
3. `/api/status` 汇总服务器内存/负载/systemd 服务/机器人登录态
4. `/api/log` 透传 `journalctl`
5. 反向代理 SnowLuma WebUI，去掉 `X-Frame-Options` / CSP，让它能嵌进面板

## 插件能力

指令（都要带 `/` 前缀，或先 @ 机器人）：

| 指令 | 作用 |
|---|---|
| `/表情 <情绪>` | 发一张 QQ 收藏表情 |
| `/表情库` | 看当前有哪些表情 |
| `/改名 <昵称>` | 改 QQ 昵称 |
| `/签名 [内容]` | 改 / 查个性签名 |
| `/头像 <url>` | 换头像 |
| `/名片 [内容]` | 改 / 查群名片 |
| `/头衔 [内容]` | 改 / 查群头衔 |
| `/状态 <文字>` | 自定义在线状态 |
| `/戳` `/赞` | 戳一戳 / 名片点赞 |
| `/说说` `/看说说` | 发 / 看 QQ 空间 |

LLM 工具：`send_emotion_sticker`、`change_nickname`、`change_signature`、`change_avatar`、`change_group_card`、`set_online_status`、`poke`、`like`、`post_qzone`、`read_qzone`。

另有三个自动化钩子：

- **自动补表情** — 回复完后按概率（默认 0.3）补一张表情，45 秒冷却
- **自动收藏** — 群里有人发图，直接 `add_custom_face` 收进收藏夹，不落盘；20 秒冷却、总量封顶 160 张
- **身份校正** — 每次请求前用 `get_stranger_info` 读机器人自己的 QQ 昵称，把"你现在叫 X，旧名 Y 已改掉"钉进 system prompt；改名后自动跟上

## 快速开始

```bash
git clone git@github.com:JunXi1000/dsh-bot.git
cd dsh-bot

# 1. 配置（下面两个文件都不在仓库里）
cp examples/panel-config.example.json   panel/config.json
cp examples/plugin-config.example.json  plugin_src/astrbot_plugin_yueying_kit/config.json

# 2. 填上你的服务器地址、SSH 私钥、QQ 号

# 3. 起面板
python panel/panel.py
```

插件装到服务器：

```bash
scp -r plugin_src/astrbot_plugin_yueying_kit root@<host>:/opt/astrbot/data/plugins/
systemctl restart astrbot
```

表情包不需要图片文件——`faces.json` 里存的是 QQ 收藏夹里的 `emoji_id`，插件用 `send_custom_face` 发，客户端看到的是原生表情而不是一张图。

## 关于仓库内容

公开仓库**不含**任何可用的秘密，以下几类通过 `.gitignore` 排除：

| 排除项 | 原因 |
|---|---|
| `dsh-key1.pem`、`*.pem` | SSH 私钥 |
| `panel/config.json` | 含服务器 IP 和 VNC 密码 |
| `panel/_remote.*`、`deploy/rsh.sh` | 含服务器地址 |
| `tunnel.bat`、`tunnel.sh`、`安装开机自动登录.bat` | 含服务器地址 |
| `deploy/05-display.sh`、`deploy/07-access.sh` | 含 VNC 密码 |
| `plugin_src/**/config.json`、`faces.json` | 含 QQ 号 |
| `qq-*.png` | 二维码 / 登录截图 |
| `stickers2/`、`plugin_src/**/stickers/` | 图片资产，体积大 |
| `.workbuddy/` | 本地工作记忆 |

需要这些文件时照着 `examples/` 里的模板自己填。

## 环境

- 服务器：Ubuntu 24.04 / 1.6G 内存，systemd 管理 5 个服务（Xvfb、fluxbox、Linux QQ、x11vnc、SnowLuma、AstrBot）
- 面板：Windows + Python 3.10+，只用标准库
- AstrBot 4.x、SnowLuma 2.x、QQ 3.2.x
