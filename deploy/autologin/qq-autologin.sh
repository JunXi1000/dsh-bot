#!/bin/bash
# QQ 一键登录自动化
# 等 QQ 登录窗口出现 → 定位蓝色「登录」按钮 → 点一下 → 校验是否进入主界面
# 由 snowluma-autologin.service 调用（User=snowluma, DISPLAY=:1）
set -u

export DISPLAY="${DISPLAY:-:1}"
export XAUTHORITY="${XAUTHORITY:-/home/snowluma/.Xauthority}"
export PATH=/usr/bin:/bin:/usr/local/bin:/opt/snowluma

FINDER="${FINDER:-/opt/snowluma/qq-find-button.py}"
CROPPER="${CROPPER:-/opt/snowluma/qq-qr-crop.py}"
SHOT=/tmp/qq-autologin.png

# 「选择验证方式」页上「QQ扫码验证」卡片的中心（680x440 窗口实测）
VERIFY_PICK_X=285
VERIFY_PICK_Y=161

# 主界面判据（实测登录窗口 679x439，主界面明显更大）
MAIN_W=760
MAIN_H=520

log() { echo "[$(date '+%F %T')] $*"; }

QR_OUT=/tmp/qq-verify-qr.png
# 二维码一旦失效（已登录 / 新一轮检测开始）就删掉，面板据此隐藏提示
clear_qr() { rm -f "$QR_OUT" 2>/dev/null; }

# 输出 "wid X Y W H"：面积最大的 QQ 窗口
pick_window() {
  local wid best="" bestarea=0
  for wid in $(xdotool search --name 'QQ' 2>/dev/null | sort -u); do
    [ "$(xwininfo -id "$wid" 2>/dev/null | awk '/Map State/ {print $3}')" = "IsViewable" ] || continue
    local info X Y W H area
    info=$(xdotool getwindowgeometry --shell "$wid" 2>/dev/null) || continue
    X=$(echo "$info" | awk -F= '/^X=/ {print $2}')
    Y=$(echo "$info" | awk -F= '/^Y=/ {print $2}')
    W=$(echo "$info" | awk -F= '/^WIDTH=/ {print $2}')
    H=$(echo "$info" | awk -F= '/^HEIGHT=/ {print $2}')
    [ -n "${W:-}" ] && [ -n "${H:-}" ] || continue
    [ "$W" -ge 300 ] && [ "$H" -ge 200 ] || continue
    area=$((W * H))
    if [ "$area" -gt "$bestarea" ]; then
      bestarea=$area
      best="$wid $X $Y $W $H"
    fi
  done
  [ -n "$best" ] && echo "$best"
}

is_main_window() { [ "$1" -ge "$MAIN_W" ] || [ "$2" -ge "$MAIN_H" ]; }

# 在窗口内相对坐标点一下。Electron 对合成事件挑剔，所以拆成
# mousemove → 等一下 → mousedown → mouseup，比 xdotool click 稳。
click_at() {
  local wid=$1 cx=$2 cy=$3
  xdotool windowactivate "$wid" 2>/dev/null
  sleep 0.4
  xdotool mousemove --window "$wid" "$cx" "$cy" 2>/dev/null
  sleep 0.5
  xdotool mousedown 1 2>/dev/null
  sleep 0.2
  xdotool mouseup 1 2>/dev/null
}

# 处理验证页：采集二维码给人工扫。
#
# QQ 会出两种验证页，都得能对付：
#   A. 直接给二维码（勾了自动登录时常见）—— 直接裁
#   B. 先让你选验证方式（「QQ扫码验证」/「短信验证码」两张卡片）—— 点进去才有码
#   C. A 的二维码过期了 —— 页面上有「刷新」按钮
# 判据交给 qq-qr-crop.py：它按白底卡片 + 黑像素占比判断到底有没有码。
handle_verify_page() {
  local wid=$1 shot=/tmp/qq-verify-win.png out=/tmp/qq-verify-qr.png
  log "未找到登录按钮 —— 进入验证页处理"
  rm -f "$out"

  local i res tag a b c d
  for i in 1 2 3; do
    if ! import -window "$wid" "$shot" 2>/dev/null; then
      log "窗口截图失败，改用整屏截图"
      import -window root /tmp/qq-autologin-fail.png 2>/dev/null
      return 0
    fi

    res=$(python3 "$CROPPER" "$shot" 2>/dev/null) || res="NONE"
    tag=${res%% *}

    case "$tag" in
      OK)
        read -r tag a b c d <<<"$res"
        convert "$shot" -crop "${c}x${d}+${a}+${b}" +repage -resize 400% "$out" 2>/dev/null
        if [ -s "$out" ]; then
          chown snowluma:snowluma "$out" 2>/dev/null
          log "二维码已保存：$out（裁 ${c}x${d}+${a}+${b}，第 $i 次尝试）"
          log "需要人工用手机 QQ 扫码"
          return 0
        fi
        ;;
      EXPIRED)
        read -r tag a b <<<"$res"
        log "二维码已过期，点击「刷新」($a,$b)（第 $i 次尝试）"
        click_at "$wid" "$a" "$b"
        sleep 3
        continue
        ;;
      *)
        if [ "$i" -eq 1 ]; then
          log "没检测到二维码 —— 判定为「选择验证方式」页，点击「QQ扫码验证」"
          click_at "$wid" "$VERIFY_PICK_X" "$VERIFY_PICK_Y"
          sleep 4
          continue
        fi
        ;;
    esac
    sleep 2
  done

  log "多次尝试仍未截到二维码，整窗截图留档：$shot"
  return 0
}

main() {
  log "=== 开始检查 QQ 登录状态 ==="
  clear_qr

  for _ in $(seq 1 60); do
    xdpyinfo >/dev/null 2>&1 && break
    sleep 2
  done

  # 等 QQ 窗口出现（最多 3 分钟）
  local win="" deadline=$((SECONDS + 180))
  while [ $SECONDS -lt $deadline ]; do
    win=$(pick_window)
    [ -n "$win" ] && break
    sleep 3
  done
  if [ -z "$win" ]; then
    log "3 分钟内没等到 QQ 窗口，放弃"
    return 1
  fi
  read -r wid X Y W H <<<"$win"
  log "QQ 窗口 wid=$wid 位置=($X,$Y) 尺寸=${W}x${H}"

  if is_main_window "$W" "$H"; then
    log "已是登录状态，无需操作"
    clear_qr
    return 0
  fi

  # 等按钮渲染出来（页面刚起来时按钮可能还没画）
  # 注：登录页勾选了「自动登录」后，QQ 会跳过登录页直奔「登录验证」，
  #     所以这里只等 30 秒；找不到按钮就走验证页处理逻辑。
  local pos="" i
  for i in $(seq 1 6); do
    win=$(pick_window)
    [ -n "$win" ] || { log "窗口消失"; return 1; }
    read -r wid X Y W H <<<"$win"
    if is_main_window "$W" "$H"; then
      log "检测到主界面，登录已完成"
      clear_qr
      return 0
    fi
    xdotool windowactivate "$wid" 2>/dev/null
    if import -window "$wid" "$SHOT" 2>/dev/null; then
      pos=$(python3 "$FINDER" "$SHOT" 2>/dev/null)
    fi
    [ -n "$pos" ] && break
    sleep 5
  done

  if [ -z "$pos" ]; then
    handle_verify_page "$wid"
    return 0
  fi

  local cx cy
  cx=$(echo "$pos" | awk '{print $1}')
  cy=$(echo "$pos" | awk '{print $2}')
  log "登录按钮位于窗口内 ($cx,$cy)，点击中"
  # 优先用窗口相对坐标点击（与截图坐标系一致，不受标题栏偏移影响）
  if ! xdotool mousemove --window "$wid" "$cx" "$cy" click 1 2>/dev/null; then
    log "窗口坐标点击失败，回退到屏幕绝对坐标 ($((X + cx)),$((Y + cy)))"
    xdotool mousemove $((X + cx)) $((Y + cy)) click 1
  fi
  log "已发送点击"

  # 校验结果（最多等 60 秒）
  local j
  for j in $(seq 1 12); do
    sleep 5
    win=$(pick_window)
    if [ -n "$win" ]; then
      read -r wid X Y W H <<<"$win"
      if is_main_window "$W" "$H"; then
        log "登录成功（主界面 ${W}x${H}）"
        clear_qr
        return 0
      fi
    fi
  done

  log "已点击但 60 秒内未进入主界面"
  handle_verify_page "$wid"
  return 0
}

main "$@"
