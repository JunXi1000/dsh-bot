#!/bin/bash
set -e
CFG=/opt/astrbot/data/cmd_config.json

echo "=== 原始文件头 ==="
head -c 3 "$CFG" | xxd | head -1

cp -a "$CFG" "/opt/astrbot/data/cmd_config.json.bak.$(date +%H%M%S)"

systemctl stop astrbot
sleep 2

python3 - <<'PY'
import json, io

CFG = '/opt/astrbot/data/cmd_config.json'
raw = open(CFG, 'rb').read()
bom = raw.startswith(b'\xef\xbb\xbf')

with open(CFG, encoding='utf-8-sig') as f:
    d = json.load(f)

# 1) 清掉 provider_source 里被误填为 API 地址的 proxy
for s in d.get('provider_sources', []):
    if s.get('proxy') and s['proxy'].startswith('http') and 'api.' in s['proxy']:
        print('清理 proxy:', s['proxy'])
        s['proxy'] = ''

# 2) 补一个 chat_completion 提供商，复用 deepseek 来源
src = None
for s in d.get('provider_sources', []):
    if s.get('id') == 'deepseek':
        src = s
        break

if src is None:
    raise SystemExit('未找到 deepseek 来源')

prov = d.setdefault('provider', [])
have = any(p.get('id') == 'deepseek' for p in prov)
if not have:
    prov.append({
        "id": "deepseek",
        "type": "openai_chat_completion",
        "provider_type": "chat_completion",
        "provider_source_id": "deepseek",
        "model": "deepseek-chat",
        "enable": True,
    })
    print('已添加 provider: deepseek / deepseek-chat')

out = json.dumps(d, ensure_ascii=False, indent=2)
with io.open(CFG, 'w', encoding='utf-8-sig' if bom else 'utf-8') as f:
    f.write(out)
print('写入完成, BOM =', bom)
PY

chown astrbot:astrbot "$CFG"
systemctl start astrbot
sleep 25
echo "=== 状态 ==="
systemctl is-active astrbot
echo "=== 模型加载日志 ==="
journalctl -u astrbot --no-pager --since '-1min' | grep -iE 'Loading model|provider|提供商|error' | tail -10
echo DONE
