#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 QQ 登录窗口截图中定位并裁出二维码。

用法:   qq-qr-crop.py <窗口截图.png>
输出:   "OK x y w h"   窗口内二维码卡片坐标（可直接喂给 convert -crop）
        "NONE"        窗口里没有二维码（可能是「选择验证方式」页，需先点击）
        "EXPIRED x y" 找到二维码区域但码已淡化，需要点 (x,y) 处的「刷新」

为什么要这么绕：
  QQ 是 Electron 圆角窗口，截图时圆角外是透明→白色，窗口四周会有一条纯白边，
  简单的"按行统计白像素"会被这条白边带偏（实测底部 63 行全白，比二维码区域还长）。
  所以改成：先按列定位卡片横向范围，再在这个范围里列出所有可能的纵向区间，
  逐个算黑像素占比，取最高的那个 —— 二维码黑模块密集，白边是 0%，天然被淘汰。
"""
import os
import subprocess
import sys

WHITE_MIN = 235      # 视为"白"的最小通道值
NEUTRAL_MAX = 10     # 三通道最大差值（中性色才算卡片/背景，排除淡粉背景）
DARK_MAX = 170       # 视为"黑"的最大通道值（截图分辨率低，二维码模块会被抗锯齿成 ~150 灰）
DARK_RATIO = 0.08    # 黑像素占比阈值：高于此判定为二维码

DEBUG = os.environ.get("QR_DEBUG") == "1"


def dbg(msg):
    if DEBUG:
        sys.stderr.write("[qr-crop] %s\n" % msg)


def img_size(path):
    out = subprocess.run(["identify", "-format", "%w %h", path],
                         capture_output=True, text=True)
    if out.returncode != 0:
        return None
    parts = out.stdout.split()
    if len(parts) < 2:
        return None
    return int(parts[0]), int(parts[1])


def img_rgb(path):
    out = subprocess.run(["convert", path, "-depth", "8", "RGB:-"],
                         capture_output=True)
    if out.returncode != 0:
        return None
    return out.stdout


def is_white(buf, i):
    r, g, b = buf[i], buf[i + 1], buf[i + 2]
    if r < WHITE_MIN or g < WHITE_MIN or b < WHITE_MIN:
        return False
    return max(r, g, b) - min(r, g, b) <= NEUTRAL_MAX


def is_dark(buf, i):
    return buf[i] < DARK_MAX and buf[i + 1] < DARK_MAX and buf[i + 2] < DARK_MAX


def spans(cnt, min_len):
    """返回所有长度达标的连续区间。阈值取峰值的 20%，避免码内列被截断。"""
    if not cnt:
        return []
    mx = max(cnt)
    if mx < 10:
        return []
    th = max(4, int(mx * 0.2))
    out, cur = [], None
    for i, v in enumerate(cnt):
        if v > th:
            cur = [i, i] if cur is None else [cur[0], i]
        else:
            if cur:
                out.append(tuple(cur))
                cur = None
    if cur:
        out.append(tuple(cur))
    return [s for s in out if s[1] - s[0] + 1 >= min_len]


def dark_ratio(buf, w, x0, x1, y0, y1, step=2):
    dark = total = 0
    for y in range(y0, y1 + 1, step):
        base = y * w * 3
        for x in range(x0, x1 + 1, step):
            total += 1
            if is_dark(buf, base + x * 3):
                dark += 1
    return (dark / total) if total else 0.0


def main():
    if len(sys.argv) < 2:
        print("NONE")
        return 0
    path = sys.argv[1]

    size = img_size(path)
    if not size:
        dbg("读取图片尺寸失败")
        print("NONE")
        return 0
    w, h = size

    buf = img_rgb(path)
    if not buf or len(buf) != w * h * 3:
        dbg("读取像素失败或长度不符")
        print("NONE")
        return 0

    # 1) 按列找所有可能的卡片横向范围
    col_cnt = [0] * w
    for y in range(0, h, 2):
        base = y * w * 3
        for x in range(w):
            if is_white(buf, base + x * 3):
                col_cnt[x] += 1

    col_spans = spans(col_cnt, 60)
    if not col_spans:
        dbg("没有找到白色卡片列")
        print("NONE")
        return 0
    dbg("横向候选: %s" % (col_spans,))

    # 2) 对每个横向候选列出纵向候选，再逐对算黑像素占比。
    #    不能简单取"最宽的一块"—— 窗口左上角的白色留白往往比二维码卡片还宽。
    best = (-1.0, 0, 0, 0, 0)
    for (xa, xb) in col_spans:
        row_cnt = [0] * h
        for y in range(h):
            base = y * w * 3
            c = 0
            for x in range(xa, xb + 1, 2):
                if is_white(buf, base + x * 3):
                    c += 1
            row_cnt[y] = c

        for (ya, yb) in spans(row_cnt, 70):
            r = dark_ratio(buf, w, xa, xb, ya, yb)
            dbg("候选 %dx%d+%d+%d 黑占比 %.3f" % (xb - xa + 1, yb - ya + 1, xa, ya, r))
            if r > best[0]:
                best = (r, xa, ya, xb, yb)

    if best[0] < 0:
        dbg("没有任何纵向候选")
        print("NONE")
        return 0

    ratio, x0, y0, x1, y1 = best
    cw, ch = x1 - x0 + 1, y1 - y0 + 1
    asr = (cw / ch) if ch else 0
    dbg("选定 %dx%d+%d+%d 黑占比 %.3f 宽高比 %.2f (阈值 %.2f)"
        % (cw, ch, x0, y0, ratio, asr, DARK_RATIO))

    if cw < 80 or ch < 80:
        print("NONE")
        return 0

    # 二维码卡片接近正方形；「选择验证方式」页的卡片是扁长横条（实测宽高比 3.3）
    if not (0.75 <= asr <= 1.45):
        dbg("宽高比不像二维码卡片，判定为其他页面")
        print("NONE")
        return 0

    if ratio >= DARK_RATIO:
        print("OK %d %d %d %d" % (x0, y0, cw, ch))
    else:
        # 卡片位置对但码很淡 —— 是「二维码已过期」，刷新按钮在卡片中下部
        print("EXPIRED %d %d" % (x0 + cw // 2, y0 + int(ch * 0.68)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
