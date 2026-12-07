# -*- coding: utf-8 -*-
"""生成只跑「waking_check 补丁 + 重启」的远程脚本。"""
import base64
import os

BASE = os.path.dirname(os.path.abspath(__file__))

with open(os.path.join(BASE, "patch_group_free_wake.py"), "rb") as f:
    B64 = base64.b64encode(f.read()).decode()

script = """export LANG=C.UTF-8
echo "== upload patch =="
mkdir -p /opt/astrbot/local-patches
echo '""" + B64 + """' | base64 -d > /opt/astrbot/local-patches/patch_group_free_wake.py
python3 -m py_compile /opt/astrbot/local-patches/patch_group_free_wake.py && echo "patcher syntax OK"

echo "== stop astrbot =="
systemctl stop astrbot
sleep 2

echo "== apply =="
python3 /opt/astrbot/local-patches/patch_group_free_wake.py
python3 -m py_compile /opt/astrbot/astrbot/core/pipeline/waking_check/stage.py && echo "stage syntax OK"
grep -n "_group_free_wake" /opt/astrbot/astrbot/core/pipeline/waking_check/stage.py | head -5

echo "== start =="
systemctl start astrbot
sleep 15
systemctl is-active astrbot
journalctl -u astrbot -n 100 --no-pager -o cat | tail -8
"""

with open(os.path.join(BASE, "_remote.sh"), "w", encoding="utf-8", newline="\n") as f:
    f.write(script)
print("written", len(script), "bytes")
