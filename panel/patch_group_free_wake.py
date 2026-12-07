# -*- coding: utf-8 -*-
"""给 AstrBot 的 waking_check 打补丁：群聊未 @ 机器人时也可按概率唤醒。

AstrBot 升级覆盖 core 目录后，重新执行本脚本即可（幂等，已打过会跳过）：
    python3 /opt/astrbot/local-patches/patch_group_free_wake.py
"""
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

HELPER_LINES = [
    "",
    "",
    "# ==== local patch: 群聊免 @ 唤醒（配置 /opt/astrbot/data/group_free_wake.json）====",
    '_GFW_CACHE = {"mtime": 0, "cfg": {}}',
    "",
    "",
    "def _group_free_wake(event):",
    '    """群消息没 @ 机器人时，按白名单群 + 概率 + 关键词决定要不要醒。"""',
    "    import json as _json",
    "    import os as _os",
    "    import random as _random",
    "",
    '    path = "/opt/astrbot/data/group_free_wake.json"',
    "    try:",
    "        st = _os.stat(path)",
    '        if _GFW_CACHE.get("mtime") != st.st_mtime:',
    '            with open(path, "r", encoding="utf-8") as f:',
    '                _GFW_CACHE["cfg"] = _json.load(f)',
    '            _GFW_CACHE["mtime"] = st.st_mtime',
    '        cfg = _GFW_CACHE["cfg"]',
    "    except Exception:",
    "        return False",
    '    if not isinstance(cfg, dict) or not cfg.get("enable"):',
    "        return False",
    "    try:",
    '        gid = str(event.get_group_id() or "")',
    "    except Exception:",
    '        gid = ""',
    '    groups = [str(g) for g in (cfg.get("groups") or [])]',
    "    if groups and gid not in groups:",
    "        return False",
    '    text = (event.message_str or "").strip()',
    '    if len(text) < int(cfg.get("min_chars", 2) or 0):',
    "        return False",
    '    for kw in cfg.get("keywords") or []:',
    "        if kw and str(kw) in text:",
    "            return True",
    "    try:",
    '        prob = float(cfg.get("probability", 0) or 0)',
    "    except Exception:",
    "        prob = 0.0",
    "    return _random.random() < prob",
    "",
]

src = src[: m.start()] + inject + src[m.start():]
src = src + "\n".join(HELPER_LINES)
open(P, "w", encoding="utf-8").write(src)
print("PATCH_OK")
