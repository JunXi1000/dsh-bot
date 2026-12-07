#!/bin/bash
# 阶段8：给当前登录的 QQ 加一条反向 WebSocket，指向 AstrBot(127.0.0.1:6199/ws)
set -euo pipefail

TOKEN=$(cat /opt/astrbot/data/snowluma_token.txt)
CFG=$(ls /opt/snowluma/config/onebot_*.json 2>/dev/null | head -1)
[ -n "$CFG" ] || { echo "找不到 onebot 配置"; exit 1; }

python3 - "$TOKEN" "$CFG" <<'PY'
import json, sys
token, path = sys.argv[1], sys.argv[2]
d = json.load(open(path, encoding='utf-8'))
nets = d.setdefault('networks', {})
clients = [c for c in nets.get('wsClients', []) if c.get('name') != 'astrbot']
clients.append({
    "name": "astrbot",
    "enabled": True,
    "url": "ws://127.0.0.1:6199/ws",
    "role": "Universal",
    "accessToken": token,
    "messageFormat": "array",
    "reportSelfMessage": False,
    "reconnectIntervalMs": 5000,
})
nets['wsClients'] = clients
json.dump(d, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
print('wsClients 写入完成:', [c['name'] for c in clients])
PY

chown snowluma:snowluma "$CFG"
chmod 600 "$CFG"
python3 -c "import json;d=json.load(open('$CFG',encoding='utf-8'));print(json.dumps(d['networks']['wsClients'],ensure_ascii=False,indent=2))"
