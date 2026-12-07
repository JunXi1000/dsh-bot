#!/bin/bash
# 阶段6：在 AstrBot 侧预置 OneBot v11 反向 WS 适配器（等 QQ 登录后由 SnowLuma 连入）
set -euo pipefail
TOKEN_FILE=/opt/astrbot/data/snowluma_token.txt

if [ ! -f "$TOKEN_FILE" ]; then
  head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$TOKEN_FILE"
fi
TOKEN=$(cat "$TOKEN_FILE")
chown astrbot:astrbot "$TOKEN_FILE"; chmod 600 "$TOKEN_FILE"

python3 - "$TOKEN" <<'PY'
import json, sys
token = sys.argv[1]
p = '/opt/astrbot/data/cmd_config.json'
d = json.load(open(p, encoding='utf-8-sig'))
plats = d.get('platform') or []
plats = [x for x in plats if x.get('type') != 'aiocqhttp']
plats.append({
    "id": "snowluma-qq",
    "type": "aiocqhttp",
    "enable": True,
    "ws_reverse_host": "127.0.0.1",
    "ws_reverse_port": 6199,
    "ws_reverse_token": token,
})
d['platform'] = plats
json.dump(d, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
print('platform entry written')
PY

chown astrbot:astrbot /opt/astrbot/data/cmd_config.json
systemctl restart astrbot
sleep 14
echo "=== 6199 监听 ==="
ss -tlnp | grep 6199 || echo "未监听 6199"
echo "=== AstrBot 平台日志 ==="
journalctl -u astrbot --no-pager -n 40 | grep -iE 'aiocqhttp|6199|platform|反向' | tail -10 || true
echo "TOKEN=$TOKEN"
