# -*- coding: utf-8 -*-
"""生成远程部署脚本 panel/_remote.sh（把本地改动打包成一段可直接喂给 ssh 的 bash）。"""
import base64
import os

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
PLUG = os.path.join(ROOT, "plugin_src", "astrbot_plugin_yueying_kit")


def b64(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()


MAIN = b64(os.path.join(PLUG, "main.py"))
CONF = b64(os.path.join(PLUG, "config.json"))

PATCH_PY = r'''# -*- coding: utf-8 -*-
"""给 AstrBot 的 waking_check 打补丁：群聊未 @ 也可按概率唤醒。
AstrBot 升级覆盖 core 后，重新执行本脚本即可。"""
import re
import sys

P = "/opt/astrbot/astrbot/core/pipeline/waking_check/stage.py"
src = open(P, encoding="utf-8").read()
if "_group_free_wake" in src:
    print("ALREADY_PATCHED")
    sys.exit(0)

pat = re.compile(
    r"        if is_wake:\s*\n"
    r"            self\._umo_auto_name_recorder\.schedule\(event\)\s*\n"
    r"        else:\s*\n"
    r"            event\.stop_event\(\)"
)
m = pat.search(src)
if not m:
    print("ANCHOR_NOT_FOUND")
    sys.exit(2)

inject = (
    "        # ---- local patch: 群聊免 @ 唤醒 ----\n"
    "        if not is_wake and not event.is_private_chat() and _group_free_wake(event):\n"
    "            is_wake = True\n"
    "            event.is_wake = True\n"
    "            event.is_at_or_wake_command = True\n"
    "\n"
)
src = src[: m.start()] + inject + src[m.start():]

helper = r'''

# ==== local patch: 群聊免 @ 唤醒（配置 /opt/astrbot/data/group_free_wake.json）====
_GFW_CACHE = {"mtime": 0, "cfg": {}}


def _group_free_wake(event):
    """群消息没 @ 机器人时，按白名单群 + 概率 + 关键词决定要不要醒。"""
    import json as _json
    import os as _os
    import random as _random

    path = "/opt/astrbot/data/group_free_wake.json"
    try:
        st = _os.stat(path)
        if _GFW_CACHE.get("mtime") != st.st_mtime:
            with open(path, "r", encoding="utf-8") as f:
                _GFW_CACHE["cfg"] = _json.load(f)
            _GFW_CACHE["mtime"] = st.st_mtime
        cfg = _GFW_CACHE["cfg"]
    except Exception:
        return False
    if not isinstance(cfg, dict) or not cfg.get("enable"):
        return False
    try:
        gid = str(event.get_group_id() or "")
    except Exception:
        gid = ""
    groups = [str(g) for g in (cfg.get("groups") or [])]
    if groups and gid not in groups:
        return False
    text = (event.message_str or "").strip()
    if len(text) < int(cfg.get("min_chars", 2) or 0):
        return False
    for kw in cfg.get("keywords") or []:
        if kw and str(kw) in text:
            return True
    try:
        prob = float(cfg.get("probability", 0) or 0)
    except Exception:
        prob = 0.0
    return _random.random() < prob
'''
open(P, "w", encoding="utf-8").write(src + helper)
print("PATCH_OK")
'''

GFW_JSON = '''{
  "enable": true,
  "groups": ["934534910"],
  "probability": 0.5,
  "min_chars": 2,
  "keywords": ["\u6708\u5f71", "\u5c0f\u5f71", "\u9cb8\u843d"]
}
'''

PATCH_B64 = base64.b64encode(PATCH_PY.encode("utf-8")).decode()
GFW_B64 = base64.b64encode(GFW_JSON.encode("utf-8")).decode()

script = f'''export LANG=C.UTF-8
TS=$(date +%m%d-%H%M%S)
BK=/opt/astrbot/local-backup-$TS
mkdir -p "$BK" /opt/astrbot/local-patches
echo "== 0. stop astrbot =="
systemctl stop astrbot
sleep 3

echo "== 1. backup =="
cp -a /opt/astrbot/astrbot/core/pipeline/waking_check/stage.py "$BK"/ 2>/dev/null
cp -a /opt/astrbot/data/plugins/astrbot_plugin_yueying_kit/main.py "$BK"/ 2>/dev/null
cp -a /opt/astrbot/data/cmd_config.json "$BK"/ 2>/dev/null
ls "$BK"

echo "== 2. main.py =="
echo '{MAIN}' | base64 -d > /tmp/yy_main.py
python3 -m py_compile /tmp/yy_main.py && echo "main.py syntax OK"
install -o astrbot -g astrbot -m 644 /tmp/yy_main.py /opt/astrbot/data/plugins/astrbot_plugin_yueying_kit/main.py
echo '{CONF}' | base64 -d > /opt/astrbot/data/plugins/astrbot_plugin_yueying_kit/config.json
chown astrbot:astrbot /opt/astrbot/data/plugins/astrbot_plugin_yueying_kit/config.json
grep -n 'llm_tool(name=' /opt/astrbot/data/plugins/astrbot_plugin_yueying_kit/main.py | head -3

echo "== 3. patch waking_check =="
echo '{PATCH_B64}' | base64 -d > /opt/astrbot/local-patches/patch_group_free_wake.py
python3 /opt/astrbot/local-patches/patch_group_free_wake.py
python3 -m py_compile /opt/astrbot/astrbot/core/pipeline/waking_check/stage.py && echo "stage syntax OK"

echo "== 4. group_free_wake.json =="
echo '{GFW_B64}' | base64 -d > /opt/astrbot/data/group_free_wake.json
cat /opt/astrbot/data/group_free_wake.json

echo "== 5. polite_silence 调低 =="
python3 - <<'PYEOF'
import json
p = '/opt/astrbot/data/config/astrbot_plugin_polite_silence_config.json'
d = json.load(open(p, encoding='utf-8-sig'))
d['trigger_percent'] = 6
d['min_ignore_minutes'] = 3
d['max_ignore_minutes'] = 30
json.dump(d, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('polite_silence trigger_percent=%s ignore=%s~%s min' % (d['trigger_percent'], d['min_ignore_minutes'], d['max_ignore_minutes']))
PYEOF

echo "== 6. reply_with_mention = False =="
python3 - <<'PYEOF'
import json
p = '/opt/astrbot/data/cmd_config.json'
raw = open(p, encoding='utf-8-sig').read()
d = json.loads(raw)
d.setdefault('platform_settings', {{}})['reply_with_mention'] = False
json.dump(d, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
print('reply_with_mention =', d['platform_settings']['reply_with_mention'])
PYEOF

echo "== 7. start astrbot =="
systemctl start astrbot
sleep 14
systemctl is-active astrbot
journalctl -u astrbot -n 60 --no-pager -o cat | grep -Ei '月影工具箱|error|traceback|waking|插件|Plugin' | tail -20
'''

out = os.path.join(BASE, "_remote.sh")
with open(out, "w", encoding="utf-8", newline="\n") as f:
    f.write(script)
print("written", out, len(script), "bytes")
