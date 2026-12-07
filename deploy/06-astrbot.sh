#!/bin/bash
# 阶段4：部署 AstrBot（源码 + venv + 清华镜像）
set -euxo pipefail

TAG=$(curl -s -m 20 https://api.github.com/repos/AstrBotDevs/AstrBot/releases/latest \
      | python3 -c 'import sys,json;print(json.load(sys.stdin)["tag_name"])')
echo "AstrBot latest release: $TAG"

rm -rf /opt/astrbot
git clone --depth 1 --branch "$TAG" \
  https://gh-proxy.com/https://github.com/AstrBotDevs/AstrBot.git /opt/astrbot
chown -R astrbot:astrbot /opt/astrbot

sudo -u astrbot python3 -m venv /opt/astrbot/venv
sudo -u astrbot /opt/astrbot/venv/bin/pip install -q --upgrade pip -i https://pypi.tuna.tsinghua.edu.cn/simple
sudo -u astrbot /opt/astrbot/venv/bin/pip install -r /opt/astrbot/requirements.txt \
  -i https://pypi.tuna.tsinghua.edu.cn/simple

echo "=== 依赖安装完成 ==="
/opt/astrbot/venv/bin/python -c "import aiohttp, quart; print('deps ok')"
