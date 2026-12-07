#!/bin/bash
# 14-astrbot-settings.sh —— 唤醒前缀 / 管理员 / 主动回复（免 @）
# 这三处是「指令不响应」「必须 @ 才回」的根因所在，重建后必须补上
set -euo pipefail

CFG=/opt/astrbot/data/cmd_config.json
# 主人 QQ 号不入库：取 $MASTER 环境变量，或 local_only/master.txt
MASTER=${MASTER:-}
[ -z "$MASTER" ] && [ -f /root/dsh-bot/local_only/master.txt ] && MASTER=$(tr -d ' \r\n' < /root/dsh-bot/local_only/master.txt)
[ -z "$MASTER" ] && { echo "!! 缺主人 QQ 号：export MASTER=xxx 或写 local_only/master.txt"; exit 1; }

systemctl stop astrbot || true
sleep 2
cp -a "$CFG" "$CFG.bak.set.$(date +%H%M%S)"

python3 - "$MASTER" <<'PY'
import json, io, sys
MASTER = sys.argv[1]
CFG = '/opt/astrbot/data/cmd_config.json'
raw = open(CFG, 'rb').read()
bom = raw.startswith(b'\xef\xbb\xbf')
d = json.loads(raw.decode('utf-8-sig'))

# 1) 唤醒前缀：空列表会让指令通道彻底失效，必须显式给值
d['wake_prefix'] = ['/', '／']
print('wake_prefix ->', d['wake_prefix'])

# 2) 管理员：代码里是精确比对 QQ 号，填昵称等于没有管理员
admins = [str(x) for x in (d.get('admins_id') or [])]
if MASTER not in admins:
    admins.append(MASTER)
d['admins_id'] = admins
print('admins_id ->', d['admins_id'])

# 3) 主动回复：不 @ 也能接话
ltm = d.setdefault('provider_ltm_settings', {})
ar = ltm.setdefault('active_reply', {})
ar.update({
    "enable": True,
    "method": "possibility_reply",
    "possibility_reply": 0.8,
    "whitelist": [],
    "group_icl_enable": True,
    "group_message_max_cnt": 150,
})
print('active_reply ->', json.dumps(ar, ensure_ascii=False))

# 4) 群聊不是每人都独立会话，否则上下文割裂
ps = d.setdefault('platform_settings', {})
ps['unique_session'] = False
print('unique_session -> False')

with io.open(CFG, 'w', encoding='utf-8-sig' if bom else 'utf-8') as f:
    f.write(json.dumps(d, ensure_ascii=False, indent=2))
print('写入完成')
PY

chown astrbot:astrbot "$CFG"
systemctl start astrbot
sleep 18
systemctl is-active astrbot
echo "完成：指令带 / 可用，群消息不再必须 @"
