#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""服务器状态快照。

由本地面板通过 SSH stdin 执行（python3 -），把服务器侧状态序列化成 JSON
输出到 stdout，供 panel.py 的 /api/status 直接转发给前端。

设计原则：任何一项采集失败都不能让整体崩掉 —— 每块独立 try/except，
失败就留空，前端有默认值兜底。
"""

import glob
import json
import os
import re
import subprocess
import time
import urllib.request

# 面板「服务状态」卡片展示的服务（与 index.html 的 SVC_NAME 对应）
SERVICES = [
    "astrbot",
    "snowluma-app",
    "snowluma-qq",
    "snowluma-x",
    "snowluma-wm",
    "snowluma-vnc",
    "snowluma-novnc",
    "xrdp",
]

_SL_CONFS = sorted(glob.glob("/opt/snowluma/config/onebot_*.json"))
SNOWLUMA_CONF = _SL_CONFS[0] if _SL_CONFS else ""
QR_PATH = "/tmp/qq-verify-qr.png"
ASTRBOT_CONF = "/opt/astrbot/data/cmd_config.json"


def read(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return ""


def parse_meminfo():
    """返回 {key: kB}"""
    out = {}
    for line in read("/proc/meminfo").splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        parts = v.strip().split()
        if parts and parts[0].isdigit():
            out[k] = int(parts[0])
    return out


def collect_sys():
    sysinfo = {}
    try:
        sysinfo["uptime"] = int(float(read("/proc/uptime").split()[0]))
    except Exception:
        sysinfo["uptime"] = 0
    try:
        la = read("/proc/loadavg").split()
        sysinfo["load"] = [round(float(x), 2) for x in la[:3]]
    except Exception:
        sysinfo["load"] = [0.0, 0.0, 0.0]
    sysinfo["cores"] = os.cpu_count() or 1
    return sysinfo


def collect_mem():
    mi = parse_meminfo()
    return {
        "total": int(mi.get("MemTotal", 0) / 1024),
        "avail": int(mi.get("MemAvailable", 0) / 1024),
        "free": int(mi.get("MemFree", 0) / 1024),
        "swap_total": int(mi.get("SwapTotal", 0) / 1024),
        "swap_free": int(mi.get("SwapFree", 0) / 1024),
    }


def collect_disk():
    try:
        st = os.statvfs("/")
        total = st.f_blocks * st.f_frsize
        free = st.f_bavail * st.f_frsize
        return {"total": total, "used": total - free, "free": free}
    except Exception:
        return {"total": 0, "used": 0, "free": 0}


def collect_services():
    """一次 systemctl show 拿全部服务，避免逐个调用拖慢探测。"""
    try:
        p = subprocess.run(
            ["systemctl", "show"] + SERVICES +
            ["--property=Id,ActiveState,UnitFileState,ActiveEnterTimestampMonotonic"],
            capture_output=True, text=True, timeout=8,
        )
        raw = p.stdout or ""
    except Exception:
        return []

    blocks, cur = [], {}
    for line in raw.splitlines():
        line = line.rstrip()
        if not line:
            if cur:
                blocks.append(cur)
                cur = {}
            continue
        if "=" in line:
            k, v = line.split("=", 1)
            cur[k] = v
    if cur:
        blocks.append(cur)

    try:
        now_mono = time.clock_gettime(time.CLOCK_MONOTONIC)
    except Exception:
        now_mono = 0.0

    out = []
    for b in blocks:
        name = b.get("Id", "")
        if name.endswith(".service"):
            name = name[: -len(".service")]
        if not name:
            continue
        age = 0
        try:
            enter = int(b.get("ActiveEnterTimestampMonotonic", "0") or 0)
            if enter > 0 and now_mono:
                age = max(0, int(now_mono - enter / 1_000_000))
        except Exception:
            age = 0
        out.append({
            "name": name,
            "active": b.get("ActiveState", "unknown"),
            "enabled": b.get("UnitFileState", "unknown"),
            "age": age,
        })
    return out


def snowluma_token():
    data = read(SNOWLUMA_CONF)
    if not data:
        return ""
    try:
        return json.loads(data)["networks"]["httpServers"][0]["accessToken"]
    except Exception:
        return ""


def onebot_action(token, action, params=None, timeout=5):
    """调用 SnowLuma 本地 OneBot HTTP API。失败返回 None。"""
    if not token:
        return None
    try:
        req = urllib.request.Request(
            "http://127.0.0.1:3000/" + action,
            data=json.dumps(params or {}).encode(),
            headers={
                "Authorization": "Bearer " + token,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as r:
            res = json.loads(r.read().decode("utf-8", "replace"))
        if res.get("retcode") not in (0, None):
            return None
        return res.get("data")
    except Exception:
        return None


def collect_bot():
    token = snowluma_token()
    bot = {"online": False, "nick": "", "qq": "", "friends": None, "groups": None}

    info = onebot_action(token, "get_login_info")
    if isinstance(info, dict) and info.get("user_id"):
        bot["online"] = True
        bot["qq"] = str(info.get("user_id", ""))
        bot["nick"] = info.get("nickname", "")

    if bot["online"]:
        friends = onebot_action(token, "get_friend_list", timeout=8)
        if isinstance(friends, list):
            bot["friends"] = len(friends)
        groups = onebot_action(token, "get_group_list", timeout=8)
        if isinstance(groups, list):
            bot["groups"] = len(groups)
    return bot


def collect_link():
    """OneBot 反向 WS 连接数（会话两端各一行，故除以 2）。"""
    try:
        p = subprocess.run(
            ["ss", "-tn", "state", "established",
             "( sport = :6199 or dport = :6199 )"],
            capture_output=True, text=True, timeout=5,
        )
        lines = [l for l in (p.stdout or "").splitlines() if "6199" in l]
        return max(0, len(lines) // 2)
    except Exception:
        return 0


def collect_llm():
    """从 AstrBot 配置里取已启用的模型提供方。"""
    raw = read(ASTRBOT_CONF)
    if not raw:
        return []
    try:
        cfg = json.loads(raw.lstrip("\ufeff"))
    except Exception:
        return []

    out = []
    for p in (cfg.get("provider") or []):
        mc = p.get("model_config") or {}
        model = mc.get("model") or p.get("model") or ""
        if model:
            out.append({"source": p.get("type", "") or p.get("id", ""), "model": model})
    if not out:
        for s in (cfg.get("provider_sources") or []):
            model = (s.get("model_config") or {}).get("model") or ""
            if model:
                out.append({"source": s.get("type", ""), "model": model})
    return out


def _dist_version(pattern):
    for path in glob.glob(pattern):
        stem = os.path.basename(path).rsplit(".dist-info", 1)[0]
        if "-" in stem:
            return stem.rsplit("-", 1)[-1]
    return ""


def _astrbot_version():
    """源码安装没有 dist-info，从包内的 __version__ 取。"""
    v = _dist_version("/opt/astrbot/venv/lib/python3*/site-packages/astrbot-*.dist-info")
    if v:
        return v
    m = re.search(r'__version__\s*=\s*["\']([^"\']+)["\']', read("/opt/astrbot/astrbot/__init__.py"))
    if m:
        return m.group(1)
    m = re.search(r'^version\s*=\s*["\']([^"\']+)["\']', read("/opt/astrbot/pyproject.toml"), re.M)
    return m.group(1) if m else ""


def collect_versions():
    ver = {"astrbot": "", "snowluma": "", "qq": ""}

    try:
        ver["astrbot"] = _astrbot_version()
    except Exception:
        pass

    try:
        ver["snowluma"] = str(json.loads(read("/opt/snowluma/package.json")).get("version", ""))
    except Exception:
        pass

    for cand in ("/opt/QQ/resources/app/package.json", "/opt/QQ/package.json"):
        try:
            v = str(json.loads(read(cand)).get("version", ""))
            if v:
                ver["qq"] = v
                break
        except Exception:
            continue
    return ver


def collect_qr():
    try:
        st = os.stat(QR_PATH)
        return {
            "exists": True,
            "size": st.st_size,
            "mtime": int(st.st_mtime),
            "age": max(0, int(time.time() - st.st_mtime)),
        }
    except Exception:
        return {"exists": False, "size": 0, "mtime": 0, "age": 0}


def main():
    data = {}
    for key, fn in (
        ("sys", collect_sys),
        ("mem", collect_mem),
        ("disk", collect_disk),
        ("services", collect_services),
        ("bot", collect_bot),
        ("link", collect_link),
        ("llm", collect_llm),
        ("versions", collect_versions),
        ("qr", collect_qr),
    ):
        try:
            data[key] = fn()
        except Exception as e:
            data[key] = None
            data.setdefault("warnings", []).append("%s: %s" % (key, e))

    print(json.dumps(data, ensure_ascii=False))


if __name__ == "__main__":
    main()
