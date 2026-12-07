# -*- coding: utf-8 -*-
"""纯标准库生成一个 .ico（PNG 内嵌），给快捷方式用。"""
import math
import os
import struct
import zlib

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
os.makedirs(OUT_DIR, exist_ok=True)


def rbox_sd(x, y, cx, cy, hw, hh, r):
    dx = abs(x - cx) - hw + r
    dy = abs(y - cy) - hh + r
    return math.hypot(max(dx, 0.0), max(dy, 0.0)) + min(max(dx, dy), 0.0) - r


def render(size, ss=4):
    W = size * ss
    acc = [[[0.0, 0.0, 0.0, 0.0] for _ in range(W)] for _ in range(W)]

    for py in range(W):
        ny = (py + 0.5) / W
        for px in range(W):
            nx = (px + 0.5) / W
            sd = rbox_sd(nx, ny, 0.5, 0.5, 0.44, 0.44, 0.23)
            if sd > 0:
                continue
            t = (nx + ny) / 2.0
            r = int(70 + (140 - 70) * t)
            g = int(130 + (95 - 130) * t)
            b = int(255 + (245 - 255) * t)

            # 眼睛
            for ex in (0.365, 0.635):
                if math.hypot(nx - ex, ny - 0.435) < 0.082:
                    r = g = b = 255
            # 微笑弧
            d = math.hypot(nx - 0.5, ny - 0.50)
            if 0.145 < d < 0.185 and ny > 0.585:
                r = g = b = 255

            acc[py][px] = [r, g, b, 255.0]

    # 下采样
    out = bytearray()
    for y in range(size):
        out.append(0)  # filter: none
        for x in range(size):
            rs = gs = bs = as_ = 0.0
            for dy in range(ss):
                for dx in range(ss):
                    p = acc[y * ss + dy][x * ss + dx]
                    rs += p[0] * p[3]
                    gs += p[1] * p[3]
                    bs += p[2] * p[3]
                    as_ += p[3]
            n = ss * ss
            if as_ <= 0:
                out += bytes((0, 0, 0, 0))
            else:
                out += bytes((int(rs / as_), int(gs / as_), int(bs / as_), int(as_ / n)))
    return bytes(out), size


def png(size):
    raw, _ = render(size)
    def chunk(tag, data):
        c = tag + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def build(sizes=(16, 32, 48, 64, 128)):
    blobs = [(s, png(s)) for s in sizes]
    n = len(blobs)
    head = struct.pack("<HHH", 0, 1, n)
    off = 6 + 16 * n
    entries, data = b"", b""
    for s, blob in blobs:
        w = 0 if s >= 256 else s
        entries += struct.pack("<BBBBHHII", w, w, 0, 0, 1, 32, len(blob), off)
        off += len(blob)
        data += blob
    return head + entries + data


if __name__ == "__main__":
    ico = os.path.join(OUT_DIR, "bot.ico")
    open(ico, "wb").write(build())
    preview = os.path.join(OUT_DIR, "preview_128.png")
    open(preview, "wb").write(png(128))
    print("ico:", ico, os.path.getsize(ico), "bytes")
    print("preview:", preview)
