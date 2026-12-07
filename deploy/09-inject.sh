#!/bin/bash
# 阶段7：开启自动注入并重启 SnowLuma，验证注入结果
set -uo pipefail

# 快速停止，避免 90s 超时
if ! grep -q '^TimeoutStopSec=' /etc/systemd/system/snowluma-app.service; then
  sed -i '/^RestartSec=5/a TimeoutStopSec=15' /etc/systemd/system/snowluma-app.service
fi

# runtime.json 打开 hookAutoLoad
python3 - <<'PY'
import json
p='/opt/snowluma/config/runtime.json'
d=json.load(open(p,encoding='utf-8'))
d['hookAutoLoad']=True
json.dump(d,open(p,'w',encoding='utf-8'),ensure_ascii=False,indent=2)
print('hookAutoLoad ->',d['hookAutoLoad'])
PY
chown snowluma:snowluma /opt/snowluma/config/runtime.json

systemctl daemon-reload
systemctl restart snowluma-app
echo "restart issued"
