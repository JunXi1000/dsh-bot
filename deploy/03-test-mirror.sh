#!/bin/bash
# 测试各镜像下载速度（取 3MB 片段）
U="SnowLuma/SnowLuma/releases/download/v2.2.1/SnowLuma-v2.2.1-linux-x64.tar.gz"
TARGETS=(
"https://ghfast.top/https://github.com/$U"
"https://gh-proxy.com/https://github.com/$U"
"https://ghproxy.net/https://github.com/$U"
"https://hk.gh-proxy.com/https://github.com/$U"
"https://github.moeyy.xyz/https://github.com/$U"
"https://github.com/$U"
)
for t in "${TARGETS[@]}"; do
  printf '%-70s ' "$(echo "$t" | cut -c1-50)"
  curl -sL -m 12 -r 0-3145728 -o /dev/null -w 'code=%{http_code} speed=%{speed_download}B/s size=%{size_download}\n' "$t" 2>/dev/null || echo FAIL
done
