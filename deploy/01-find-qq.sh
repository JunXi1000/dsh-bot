#!/bin/bash
# 查找 Linux QQ 官方 deb 下载地址
set -u
UA='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
curl -sL -m 30 -A "$UA" https://im.qq.com/linuxqq/download.html -o /tmp/qq.html
echo "PAGE_SIZE=$(wc -c < /tmp/qq.html)"
echo "--- deb urls in page ---"
grep -oE 'https?://[^"'"'"' <>]*\.deb' /tmp/qq.html | sort -u
echo "--- dldir refs ---"
grep -oE 'https?://dldir1[^"'"'"' <>]{0,120}' /tmp/qq.html | sort -u | head -20
echo "--- js bundle refs ---"
grep -oE 'https?://[^"'"'"' <>]*\.js' /tmp/qq.html | sort -u | head -20
