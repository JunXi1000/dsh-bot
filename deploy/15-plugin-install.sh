#!/bin/bash
# 15-plugin-install.sh —— 安装月影工具箱插件并注入运行配置
# 代码来自仓库 plugin_src/，敏感配置（QQ 号 / 表情 ID）来自 local_only/
set -euo pipefail

SRC=/root/dsh-bot/plugin_src/astrbot_plugin_yueying_kit
DST=/opt/astrbot/data/plugins/astrbot_plugin_yueying_kit
LO=/root/dsh-bot/local_only

[ -d "$SRC" ] || { echo "!! 缺 $SRC"; exit 1; }

mkdir -p "$DST"
cp -f "$SRC/main.py" "$SRC/metadata.yaml" "$DST"/
[ -f "$SRC/README.md" ] && cp -f "$SRC/README.md" "$DST"/

# 运行配置：优先用本机恢复出来的版本
for f in config.json faces.json; do
  if [ -f "$LO/$f" ]; then
    cp -f "$LO/$f" "$DST/$f"
    echo "注入 $f（$(wc -c < "$DST/$f") 字节）"
  else
    echo "!! 缺 $LO/$f —— 插件会起不来（缺 appid / token / 表情表）"
  fi
done

chown -R astrbot:astrbot "$DST"
systemctl restart astrbot
sleep 20

echo "=== 插件加载日志 ==="
journalctl -u astrbot --since '40s ago' --no-pager -o cat 2>/dev/null \
  | grep -aE '工具箱|收藏表情|身份校正|Traceback|ImportError' | tail -8 || true

echo "=== 提示 ==="
echo "faces.json 里的 emoji_id 属于 QQ 账号收藏夹（服务端），重新登录后仍然有效；"
echo "但 QQ 若清空过收藏夹，需要重跑 add_custom_face 重新导入。"
