#!/bin/bash
# 00-restore.sh —— 从「重装后的空系统」一路重建到机器人上线
#
# 前置：/root/dsh-bot 下已有完整代码（git clone + 本目录敏感脚本）
# 用法：bash /root/dsh-bot/deploy/00-restore.sh [起始步骤号]
#
# 每一步都可单独重跑；失败即停，日志留在 /root/restore-<时间>.log
set -uo pipefail

REPO=/root/dsh-bot
LOG=/root/restore-$(date +%m%d-%H%M).log
START=${1:-2}

[ "$(id -u)" = "0" ] || { echo "必须 root 运行"; exit 1; }
[ -d "$REPO/deploy" ] || { echo "缺少 $REPO/deploy，先 clone 仓库"; exit 1; }

log() { echo "[$(date +%H:%M:%S)] $*" | tee -a "$LOG"; }

# 敏感脚本不在仓库里（含 IP / 密码），必须在本地 scp 上来
for f in 05-display.sh 07-access.sh; do
  if [ ! -f "$REPO/deploy/$f" ]; then
    echo "!! 缺少 $REPO/deploy/$f"
    echo "   这个文件含 VNC 密码，被 .gitignore 排除，需要从本机 scp 上传后再跑。"
    exit 1
  fi
done

cd "$REPO/deploy" || exit 1

run_step() {
  local num="$1" name="$2" script="$3"
  [ "$num" -lt "$START" ] && { log "跳过 $script"; return 0; }
  [ -f "$script" ] || { log "!! 缺脚本 $script"; return 1; }
  log "===== [$num] $name —— $script ====="
  if bash "$script" >>"$LOG" 2>&1; then
    log "[$num] OK"
  else
    log "[$num] FAILED，看 $LOG 尾部"; tail -25 "$LOG"; exit 1
  fi
}

run_step 2  "系统基础环境 + Linux QQ + SnowLuma 包" 02-base.sh
run_step 4  "解包 SnowLuma"                        04-snowluma.sh
run_step 5  "虚拟屏幕 / VNC / noVNC / xrdp"         05-display.sh
run_step 6  "部署 AstrBot（源码 + venv）"           06-astrbot.sh
run_step 7  "收紧监听 + 远程桌面"                   07-access.sh
run_step 8  "AstrBot 侧 OneBot v11 反向 WS"        08-bind-prep.sh
run_step 9  "开启注入并重启 SnowLuma"               09-inject.sh
run_step 10 "SnowLuma 加反向 WS 客户端"             10-wire-astrbot.sh
run_step 11 "provider 结构修复"                     11-fix-provider.sh
run_step 13 "写入 DeepSeek key"                     13-provider-key.sh
run_step 14 "唤醒前缀 / 管理员 / 主动回复"          14-astrbot-settings.sh
run_step 15 "安装月影工具箱插件"                    15-plugin-install.sh
run_step 12 "QQ 一键登录自动化"                     12-autologin.sh

log "=============================="
log "全部完成。日志：$LOG"
log "下一步："
log "  1) 扫码登录 QQ（见 qq-autologin 日志 / 面板二维码）"
log "  2) 登录后 systemctl restart astrbot"
log "  3) 群里发 /状态 验证指令通道"
