#!/bin/bash
# 安装 QQ 一键登录自动化：脚本 + 定位器 + systemd 单元
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"

install -m 755 "$SRC/qq-autologin.sh"   /opt/snowluma/qq-autologin.sh
install -m 755 "$SRC/qq-find-button.py" /opt/snowluma/qq-find-button.py
install -m 644 "$SRC/snowluma-autologin.service" /etc/systemd/system/snowluma-autologin.service

# 确保依赖存在
for pkg in xdotool imagemagick x11-utils; do
  dpkg -s "$pkg" >/dev/null 2>&1 || apt-get install -y --no-install-recommends "$pkg" >/dev/null 2>&1 || true
done

systemctl daemon-reload
systemctl enable snowluma-autologin.service >/dev/null 2>&1

echo "已安装："
echo "  /opt/snowluma/qq-autologin.sh"
echo "  /opt/snowluma/qq-find-button.py"
echo "  /etc/systemd/system/snowluma-autologin.service"
echo -n "开机自启："
systemctl is-enabled snowluma-autologin.service
