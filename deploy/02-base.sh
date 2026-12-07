#!/bin/bash
# 阶段1：系统基础环境（swap / 依赖 / 用户 / Linux QQ / 热更新冻结 / SnowLuma 包）
set -euxo pipefail
export DEBIAN_FRONTEND=noninteractive

QQ_DEB_URL="https://qqdl.gtimg.cn/qqfile/QQNT/9.9.33/release/3f89efc5/QQ_3.2.32_260812_amd64_01.deb"
SL_URL="https://github.com/SnowLuma/SnowLuma/releases/download/v2.2.1/SnowLuma-v2.2.1-linux-x64.tar.gz"

echo "=== 1. swap (内存仅 1.6G) ==="
if ! swapon --show | grep -q swapfile; then
  fallocate -l 4G /swapfile || dd if=/dev/zero of=/swapfile bs=1M count=4096
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  grep -q '/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
sysctl -w vm.swappiness=20 >/dev/null
grep -q 'vm.swappiness' /etc/sysctl.conf || echo 'vm.swappiness=20' >> /etc/sysctl.conf

echo "=== 2. 创建用户 ==="
id snowluma >/dev/null 2>&1 || useradd -m -s /bin/bash snowluma
id astrbot  >/dev/null 2>&1 || useradd -m -s /bin/bash astrbot
echo 'snowluma:SL_BOT_PASS_2026' | chpasswd
echo 'astrbot:AB_BOT_PASS_2026'  | chpasswd
usermod -aG audio,video snowluma || true

echo "=== 3. apt 依赖 ==="
apt-get update -qq
apt-get install -y --no-install-recommends \
  curl ca-certificates git unzip tar procps htop vim tmux \
  xvfb x11vnc x11-utils fluxbox dbus-x11 \
  novnc python3-websockify \
  fontconfig fonts-noto-cjk \
  xrdp \
  libgbm1 libnss3 libasound2t64 libgtk-3-0 libxshmfence1 libxdamage1 \
  libdrm2 libxkbcommon0 libxfixes3 libxtst6 libxi6 libcups2 \
  python3-venv python3-pip

echo "=== 4. 安装 Linux QQ 3.2.32 ==="
cd /tmp
if [ ! -f qq.deb ]; then
  curl -fL --retry 3 -m 600 -o qq.deb "$QQ_DEB_URL"
fi
apt-get install -y /tmp/qq.deb || { dpkg -i /tmp/qq.deb || true; apt-get install -f -y; }
ls -l /opt/QQ/qq

echo "=== 5. 冻结 QQ 静默热更新 ==="
grep -q 'qqpatch.gtimg.cn' /etc/hosts || echo '0.0.0.0 qqpatch.gtimg.cn' >> /etc/hosts
grep -q 'qqpatch.gtimg.cn' /etc/hosts && tail -3 /etc/hosts

echo "=== 6. 下载 SnowLuma v2.2.1 (full, 自带 Node) ==="
cd /tmp
if [ ! -f sl.tar.gz ]; then
  curl -fL --retry 3 -m 900 -o sl.tar.gz "$SL_URL"
fi
mkdir -p /opt/snowluma
rm -rf /opt/snowluma.new && mkdir -p /opt/snowluma.new
tar -xzf sl.tar.gz -C /opt/snowluma.new --strip-components=1
rm -rf /opt/snowluma && mv /opt/snowluma.new /opt/snowluma
chown -R snowluma:snowluma /opt/snowluma
echo "--- 目录结构 ---"
ls -la /opt/snowluma
echo "--- node 位置 ---"
find /opt/snowluma -maxdepth 3 -name 'node' -type f 2>/dev/null | head

echo "=== DONE stage1 ==="
free -h
