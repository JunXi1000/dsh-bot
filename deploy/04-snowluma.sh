#!/bin/bash
# 阶段2：下载解包 SnowLuma（走 gh-proxy 加速），并检查包结构
set -euxo pipefail
cd /tmp
rm -f sl.tar.gz
curl -fL --retry 3 -m 600 -o sl.tar.gz \
  "https://gh-proxy.com/https://github.com/SnowLuma/SnowLuma/releases/download/v2.2.1/SnowLuma-v2.2.1-linux-x64.tar.gz"
ls -lh sl.tar.gz
tar -tzf sl.tar.gz | head -20
rm -rf /opt/snowluma.new && mkdir -p /opt/snowluma.new
tar -xzf sl.tar.gz -C /opt/snowluma.new --strip-components=1
rm -rf /opt/snowluma && mv /opt/snowluma.new /opt/snowluma
chown -R snowluma:snowluma /opt/snowluma
echo "=== 顶层 ==="
ls -la /opt/snowluma
echo "=== launcher.sh ==="
cat /opt/snowluma/launcher.sh 2>/dev/null | head -60
echo "=== node 二进制 ==="
find /opt/snowluma -maxdepth 4 -name node -type f -exec ls -lh {} \; 2>/dev/null | head
