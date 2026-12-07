#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在 QQ 登录窗口中定位蓝色主按钮（「登录」/「一键登录」）。

用法:   qq-find-button.py <窗口截图.png>
输出:   "x y"（窗口内相对坐标）；找不到则无输出、返回 0

判据来自实测：按钮为纯品牌蓝 #0099FF，位于窗口水平居中、垂直约 80% 处，
宽度约为窗口的 24%，高度约 30px。因此按"横贯的蓝色色带"来找最稳妥。
"""
import subprocess
import sys


def img_size(path):
    out = subprocess.run(["identify", "-format", "%w %h", path],
                         capture_output=True, text=True)
    if out.returncode != 0:
        return None
    parts = out.stdout.split()
    return int(parts[0]), int(parts[1])


def img_rgb(path):
    out = subprocess.run(["convert", path, "-depth", "8", "RGB:-"],
                         capture_output=True)
    if out.returncode != 0:
        return None
    return out.stdout


def find_button(w, h, buf):
    def is_blue(i):
        r = buf[i]
        g = buf[i + 1]
        b = buf[i + 2]
        return b >= 170 and r <= 130 and (b - r) >= 90 and 100 <= g <= 230

    y_from = int(h * 0.25)          # 跳过顶部 logo 区
    need = max(6, int(w * 0.15))    # 一行至少这么多蓝像素才算"横贯"

    rows = {}
    span = {}
    for y in range(y_from, h):
        base = y * w * 3
        cnt = 0
        xmin = w
        xmax = -1
        for x in range(w):
            if is_blue(base + x * 3):
                cnt += 1
                if x < xmin:
                    xmin = x
                if x > xmax:
                    xmax = x
        rows[y] = cnt
        span[y] = (xmin, xmax)

    bands = []
    cur = None
    for y in range(y_from, h):
        if rows[y] >= need:
            if cur is None:
                cur = [y, y]
            else:
                cur[1] = y
        else:
            if cur:
                bands.append(tuple(cur))
                cur = None
    if cur:
        bands.append(tuple(cur))

    # 只保留像按钮的色带：高度合理、横向够宽
    min_width = int(w * 0.10)
    bands = [b for b in bands
             if 12 <= (b[1] - b[0] + 1) <= 110
             and span[b[0]][1] - span[b[0]][0] >= min_width]
    if not bands:
        return None

    y0, y1 = max(bands, key=lambda b: b[1] - b[0])
    cy = (y0 + y1) // 2
    xmin, xmax = span[cy]
    if xmax <= xmin:
        return None
    return (xmin + xmax) // 2, cy


def main():
    if len(sys.argv) < 2:
        return 2
    path = sys.argv[1]
    size = img_size(path)
    if not size:
        return 1
    w, h = size
    if w < 200 or h < 200:
        return 1
    buf = img_rgb(path)
    if not buf or len(buf) < w * h * 3:
        return 1
    pos = find_button(w, h, buf)
    if pos:
        print("%d %d" % pos)
    return 0


if __name__ == "__main__":
    sys.exit(main())
