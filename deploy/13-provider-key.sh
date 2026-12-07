#!/bin/bash
# 13-provider-key.sh —— 写入 DeepSeek API Key 并挂上 provider
# key 来源优先级：$1 > /root/dsh-bot/local_only/deepseek_key.txt
set -euo pipefail

CFG=/opt/astrbot/data/cmd_config.json
KEY=${1:-}
[ -z "$KEY" ] && [ -f /root/dsh-bot/local_only/deepseek_key.txt ] && KEY=$(tr -d ' \r\n' < /root/dsh-bot/local_only/deepseek_key.txt)
[ -z "$KEY" ] && { echo "!! 没有 API key：传参或放到 /root/dsh-bot/local_only/deepseek_key.txt"; exit 1; }

echo "key 前缀 ${KEY:0:7}***  长度 ${#KEY}"

systemctl stop astrbot || true
sleep 2
cp -a "$CFG" "$CFG.bak.key.$(date +%H%M%S)"

python3 - "$KEY" <<'PY'
import json, io, sys
KEY = sys.argv[1]
CFG = '/opt/astrbot/data/cmd_config.json'
raw = open(CFG, 'rb').read()
bom = raw.startswith(b'\xef\xbb\xbf')
d = json.loads(raw.decode('utf-8-sig'))

srcs = d.setdefault('provider_sources', [])
cur = next((s for s in srcs if s.get('id') == 'deepseek'), None)
if cur:
    cur['api_key'] = KEY
    cur.setdefault('base_url', 'https://api.deepseek.com/v1')
    cur.setdefault('type', 'openai')
    cur['proxy'] = ''
    print('已更新 provider_source: deepseek')
else:
    srcs.append({
        "id": "deepseek",
        "type": "openai",
        "api_key": KEY,
        "base_url": "https://api.deepseek.com/v1",
        "proxy": "",
        "timeout": 120,
    })
    print('已新建 provider_source: deepseek')

provs = d.setdefault('provider', [])
if not any(p.get('id') == 'deepseek' for p in provs):
    provs.append({
        "id": "deepseek",
        "type": "openai_chat_completion",
        "provider_type": "chat_completion",
        "provider_source_id": "deepseek",
        "model": "deepseek-chat",
        "enable": True,
    })
    print('已新建 provider: deepseek-chat')
else:
    for p in provs:
        if p.get('id') == 'deepseek':
            p['enable'] = True
    print('provider 已存在，置为启用')

with io.open(CFG, 'w', encoding='utf-8-sig' if bom else 'utf-8') as f:
    f.write(json.dumps(d, ensure_ascii=False, indent=2))
print('写入完成，BOM =', bom)
PY

chown astrbot:astrbot "$CFG"
systemctl start astrbot
sleep 22

echo "=== provider 相关日志 ==="
journalctl -u astrbot --since '40s ago' --no-pager -o cat 2>/dev/null \
  | grep -aiE 'provider|deepseek|模型|traceback|error' | tail -12 || true

echo "=== 提示 ==="
echo "若上面出现 provider 初始化报错（字段不匹配），到面板 6185 → 服务提供商"
echo "手动添加：OpenAI 兼容 / https://api.deepseek.com/v1 / deepseek-chat / 填同一个 key"
