# -*- coding: utf-8 -*-
"""
QQ Bot 本地管理面板

职责：
  1. 建立并托管 SSH 隧道（面板自己拉起 ssh 进程，窗口关闭即断开）
  2. 提供状态 API（服务器指标 / systemd 服务 / 机器人信息）
  3. 提供日志 API（journalctl 实时读取）
  4. 反向代理 SnowLuma WebUI（去掉 X-Frame-Options/CSP，使其可被 iframe 嵌入）
  5. 托管单页界面
"""
import atexit
import base64
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
CFG = json.load(open(os.path.join(BASE, "config.json"), encoding="utf-8"))

LOCAL = os.path.join(os.environ.get("LOCALAPPDATA") or BASE, "QQBotPanel")
os.makedirs(LOCAL, exist_ok=True)

PANEL_PORT = int(CFG.get("panel_port", 8099))
FORWARDS = [tuple(x) for x in CFG.get("forwards", [])]
PROXY_PORT = int(CFG.get("snowluma_proxy_port", 5100))
NO_BROWSER = os.environ.get("PANEL_NO_BROWSER") == "1"
UPSTREAM = ("127.0.0.1", int(CFG.get("snowluma_upstream_port", 5099)))

PANEL_LOG = os.path.join(LOCAL, "panel.log")
CREATE_NO_WINDOW = 0x08000000


def _ensure_stdio():
    """pythonw.exe 没有控制台，sys.stdout/stderr 是 None，任何 print 都会抛异常。
    这里把它们重定向到本地日志文件，顺便也能事后排查启动失败。"""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        if os.path.isfile(PANEL_LOG) and os.path.getsize(PANEL_LOG) > 2 * 1024 * 1024:
            os.replace(PANEL_LOG, PANEL_LOG + ".1")
    except Exception:
        pass
    try:
        f = open(PANEL_LOG, "a", encoding="utf-8", buffering=1)
    except Exception:
        f = open(os.devnull, "w", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = f
    if sys.stderr is None:
        sys.stderr = f


def _has_console():
    """是否运行在真实控制台窗口里（双击 bat = 有，pythonw = 没有）。"""
    if os.name != "nt":
        return True
    try:
        import ctypes

        return bool(ctypes.windll.kernel32.GetConsoleWindow())
    except Exception:
        return sys.stdout is not None


_ensure_stdio()
HAS_CONSOLE = _has_console()

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


def log(msg):
    print("  " + msg, flush=True)


def banner(msg):
    print("\n" + msg, flush=True)


# --------------------------------------------------------------------------
# ssh / 密钥
# --------------------------------------------------------------------------
def find_ssh():
    cands = [
        r"C:\Windows\System32\OpenSSH\ssh.exe",
        r"C:\Program Files\OpenSSH\ssh.exe",
        shutil.which("ssh"),
    ]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    raise SystemExit("未找到 ssh.exe，请确认 Windows 已安装 OpenSSH 客户端")


SSH = find_ssh()


def prepare_key():
    """把密钥复制到受限目录，并收紧 ACL —— Windows OpenSSH 会拒绝权限过宽的私钥。"""
    src = CFG.get("key_source", "dsh-key1.pem")
    if not os.path.isabs(src):
        src = os.path.join(ROOT, src)
    if not os.path.isfile(src):
        raise SystemExit("找不到私钥：%s" % src)

    dst = os.path.join(LOCAL, "id_key.pem")
    fresh = not os.path.isfile(dst) or os.path.getmtime(dst) < os.path.getmtime(src)
    if fresh:
        shutil.copy2(src, dst)
        log("已同步私钥到本地受限目录")
        user = os.environ.get("USERNAME", "")
        if user:
            try:
                subprocess.run(
                    ["icacls", dst, "/inheritance:r", "/grant:r", "%s:R" % user],
                    capture_output=True,
                    timeout=20,
                )
            except Exception as e:
                log("收紧密钥权限失败（如 ssh 能连上可忽略）：%s" % e)
    return dst


KEY = prepare_key()
TARGET = "%s@%s" % (CFG.get("user", "root"), CFG["host"])

SSH_PROC = None
SSH_OWNED = False
SSH_LOG = os.path.join(LOCAL, "ssh.log")
_ssh_lock = threading.Lock()


def port_open(port, host="127.0.0.1", timeout=0.4):
    s = socket.socket()
    s.settimeout(timeout)
    try:
        s.connect((host, port))
        return True
    except Exception:
        return False
    finally:
        s.close()


def all_forwarded():
    return all(port_open(p) for p, _ in FORWARDS)


_JOBS = []


def _kill_with_parent(proc):
    """把子进程绑进一个作业对象：本进程无论怎么退出，ssh 都会被一起终止。"""
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [("a", ctypes.c_ulonglong), ("b", ctypes.c_ulonglong),
                        ("c", ctypes.c_ulonglong), ("d", ctypes.c_ulonglong),
                        ("e", ctypes.c_ulonglong), ("f", ctypes.c_ulonglong)]

        class BASIC(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64),
                        ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD),
                        ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t),
                        ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t),
                        ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class EXT(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", BASIC), ("IoInfo", IO_COUNTERS),
                        ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
        JobObjectExtendedLimitInformation = 9

        job = k32.CreateJobObjectW(None, None)
        if not job:
            return
        info = EXT()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not k32.SetInformationJobObject(
            job, JobObjectExtendedLimitInformation, ctypes.byref(info), ctypes.sizeof(info)
        ):
            return
        if not k32.AssignProcessToJobObject(job, int(proc._handle)):
            return
        _JOBS.append(job)  # 保持句柄存活
    except Exception:
        pass


def start_tunnel():
    global SSH_PROC, SSH_OWNED
    if all_forwarded():
        log("检测到已存在的隧道，直接复用（关闭面板不会断开它）")
        SSH_OWNED = False
        return True

    args = [
        SSH,
        "-N",
        "-o", "BatchMode=yes",
        "-o", "ExitOnForwardFailure=yes",
        "-o", "StrictHostKeyChecking=accept-new",
        "-o", "ConnectTimeout=12",
        # 心跳调紧：运营商 NAT / 代理会在空闲几分钟后悄悄丢连接，
        # 30s×3 要 90s 才发现，15s×3 只用 45s，看门狗能更快重建。
        "-o", "TCPKeepAlive=yes",
        "-o", "ServerAliveInterval=15",
        "-o", "ServerAliveCountMax=3",
        "-i", KEY,
    ]
    for lp, rp in FORWARDS:
        args += ["-L", "%d:127.0.0.1:%d" % (lp, rp)]
    args.append(TARGET)

    # 永远不要给 ssh 分配控制台窗口：无窗口启动时 Windows 会给控制台子进程
    # 新建一个黑窗口；有控制台时它又会跟着窗口一起消失。生命周期统一交给下面的
    # 作业对象（KILL_ON_JOB_CLOSE）管理，两种模式行为一致。
    flags = CREATE_NO_WINDOW
    fh = open(SSH_LOG, "wb")
    try:
        SSH_PROC = subprocess.Popen(args, stdout=fh, stderr=fh, creationflags=flags)
    except Exception as e:
        banner("启动 ssh 进程失败：%s" % e)
        banner("命令：" + " ".join(args))
        try:
            fh.close()
        except Exception:
            pass
        return False
    SSH_OWNED = True
    _kill_with_parent(SSH_PROC)
    log("正在建立 SSH 隧道 -> %s" % TARGET)

    deadline = time.time() + 30
    while time.time() < deadline:
        if all_forwarded():
            return True
        if SSH_PROC.poll() is not None:
            break
        time.sleep(0.4)
    try:
        fh.close()
    except Exception:
        pass
    if all_forwarded():
        return True

    banner("隧道建立失败，ssh 输出如下：")
    try:
        print(open(SSH_LOG, "r", encoding="utf-8", errors="replace").read()[-1500:])
    except Exception:
        pass
    return False


def stop_tunnel():
    global SSH_PROC
    with _ssh_lock:
        if SSH_PROC is not None and SSH_PROC.poll() is None:
            try:
                SSH_PROC.terminate()
                SSH_PROC.wait(timeout=4)
            except Exception:
                try:
                    SSH_PROC.kill()
                except Exception:
                    pass
            log("SSH 隧道已切断")
        SSH_PROC = None


def _exit_handler(signum, frame):
    stop_tunnel()
    os._exit(0)


def ssh_log_tail(n=600):
    try:
        with open(SSH_LOG, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()[-n:].strip()
    except Exception:
        return ""


def restart_tunnel():
    """断开并重建隧道（无窗口运行时唯一的自救入口）。"""
    stop_tunnel()
    time.sleep(0.3)
    ok = start_tunnel()
    with _cache_lock:
        _cache["ts"] = 0.0
    return ok


def _ssh_alive():
    return SSH_PROC is not None and SSH_PROC.poll() is None


def tunnel_watchdog(interval=15):
    """隧道看门狗。

    背景：ssh -N 隧道会因为运营商 NAT 超时、代理切换、笔记本休眠等原因被
    "Connection reset"，进程直接退出；而无窗口模式下没人能看见、没人会去点
    「重连隧道」，于是面板一直显示脱机，只能手动重开面板。
    这里每 15 秒巡检一次转发端口，掉了就自动重建，并做指数退避以免刷爆 sshd。
    """
    time.sleep(6)
    fail = 0
    next_try = 0.0
    while True:
        time.sleep(interval)
        try:
            if all_forwarded():
                if fail:
                    log("看门狗：隧道已恢复正常")
                fail = 0
                next_try = 0.0
                continue

            now = time.time()
            if now < next_try:
                continue

            # 第一次发现异常且 ssh 进程还活着：可能刚起步，给一次宽限
            if fail == 0 and _ssh_alive():
                fail = 1
                next_try = now + 5
                continue

            fail += 1
            next_try = now + min(120, 15 * (2 ** min(fail - 1, 3)))
            tail = ssh_log_tail(200).replace("\n", " ").strip()
            log("看门狗：隧道断开，正在重建（第 %d 次）%s"
                % (fail, ("｜" + tail) if tail else ""))
            try:
                restart_tunnel()
            except Exception as e:
                log("看门狗：重建异常 %s" % e)
            if all_forwarded():
                log("看门狗：隧道已重建")
                fail = 0
                next_try = 0.0
            else:
                log("看门狗：重建失败，%d 秒后重试" % int(max(1, next_try - time.time())))
        except Exception as e:
            log("看门狗运行异常：%s" % e)


for _sig in ("SIGINT", "SIGTERM", "SIGBREAK"):
    if hasattr(signal, _sig):
        try:
            signal.signal(getattr(signal, _sig), _exit_handler)
        except Exception:
            pass
if hasattr(signal, "CTRL_CLOSE_EVENT"):
    try:
        signal.signal(signal.CTRL_CLOSE_EVENT, _exit_handler)
    except Exception:
        pass
atexit.register(stop_tunnel)


# --------------------------------------------------------------------------
# 远程探测
# --------------------------------------------------------------------------
PROBE_SRC = open(os.path.join(BASE, "remote_probe.py"), encoding="utf-8").read()
_cache = {"ts": 0.0, "data": None, "err": None}
_cache_lock = threading.Lock()


def ssh_run(remote_cmd=None, stdin_text=None, timeout=30):
    args = [
        SSH,
        "-o", "BatchMode=yes",
        "-o", "StrictHostKeyChecking=accept-new",
        "-o", "ConnectTimeout=8",
        "-i", KEY,
        TARGET,
    ]
    if remote_cmd:
        args.append(remote_cmd)
    try:
        r = subprocess.run(
            args,
            input=stdin_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=0x08000000 if os.name == "nt" else 0,
        )
        return r.stdout, r.stderr, r.returncode
    except Exception as e:
        return "", str(e), -1


# ---- QQ 登录验证二维码 ----
# QQ 每次重启都会要求手机验证，autologin 服务检测到验证页时会把二维码裁到
# /tmp/qq-verify-qr.png。这里按 mtime 做缓存，避免 5 秒刷新时反复走 SSH 拉图。
_qr_cache = {"mtime": 0, "data": None}
_qr_lock = threading.Lock()


def fetch_qr(mtime=None):
    if mtime and _qr_cache["data"] and _qr_cache["mtime"] == mtime:
        return _qr_cache["data"]
    with _qr_lock:
        if mtime and _qr_cache["data"] and _qr_cache["mtime"] == mtime:
            return _qr_cache["data"]
        out, err, rc = ssh_run(
            remote_cmd="base64 -w0 /tmp/qq-verify-qr.png 2>/dev/null", timeout=25
        )
        txt = "".join((out or "").split())
        if not txt:
            return None
        try:
            img = base64.b64decode(txt)
        except Exception:
            return None
        _qr_cache["mtime"] = mtime or 0
        _qr_cache["data"] = img
        return img


def refresh_qr():
    """让服务器重新截取当前 QQ 验证页的二维码（不重启 QQ）。

    注意用 restart 而不是 start：该服务是 Type=oneshot + RemainAfterExit=yes，
    已经 active 时 start 不会重新执行，只有 restart 才会重跑脚本。
    """
    out, err, rc = ssh_run(
        remote_cmd="systemctl restart snowluma-autologin.service >/dev/null 2>&1; sleep 1; "
                   "stat -c '%Y %s' /tmp/qq-verify-qr.png 2>/dev/null",
        timeout=150,
    )
    return (out or "").strip()


def get_status(force=False):
    now = time.time()
    with _cache_lock:
        if not force and _cache["data"] and now - _cache["ts"] < 5:
            return _cache["data"]

    out, err, rc = ssh_run(remote_cmd="python3 -", stdin_text=PROBE_SRC, timeout=35)
    data = None
    if out.strip():
        try:
            data = json.loads(out)
        except Exception:
            data = None
    if data is None:
        data = {"error": (err or "探测失败")[-400:]}
    data["ts"] = int(time.time())
    data["host"] = CFG["host"]
    data["vnc"] = CFG.get("vnc_password", "")
    data["tunnel"] = {
        "ok": all_forwarded(),
        "owned": SSH_OWNED,
        "ports": [{"port": p, "ok": port_open(p)} for p, _ in FORWARDS],
        "log": "" if all_forwarded() else ssh_log_tail(),
    }
    with _cache_lock:
        _cache["data"] = data
        _cache["ts"] = time.time()
    return data


SVC_WHITELIST = {
    "astrbot",
    "snowluma-app",
    "snowluma-qq",
    "snowluma-x",
    "snowluma-wm",
    "snowluma-vnc",
    "snowluma-novnc",
    "xrdp",
}


def get_logs(svc, lines):
    if svc not in SVC_WHITELIST:
        svc = "astrbot"
    lines = max(20, min(int(lines), 800))
    cmd = "journalctl -u %s -n %d --no-pager -o short-iso 2>&1 | tail -n %d" % (
        svc,
        lines,
        lines,
    )
    out, err, rc = ssh_run(remote_cmd=cmd, timeout=25)
    return out if out else (err or "（无输出）")


# --------------------------------------------------------------------------
# SnowLuma 反代：去掉 X-Frame-Options / CSP，并透传 WebSocket
# --------------------------------------------------------------------------
class ProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _forward(self):
        try:
            up = socket.create_connection(UPSTREAM, timeout=30)
        except Exception:
            self.send_error(502, "upstream unreachable")
            return
        try:
            upgrade = (self.headers.get("Upgrade") or "").lower() == "websocket"
            head = ["%s %s HTTP/1.1" % (self.command, self.path)]
            for k, v in self.headers.items():
                lk = k.lower()
                if lk in ("connection", "proxy-connection", "keep-alive"):
                    continue
                if lk == "host":
                    v = "%s:%d" % UPSTREAM
                head.append("%s: %s" % (k, v))
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n) if n > 0 else b""
            head.append("Connection: Upgrade" if upgrade else "Connection: close")
            up.sendall(("\r\n".join(head) + "\r\n\r\n").encode("latin-1") + body)

            buf = b""
            while b"\r\n\r\n" not in buf and len(buf) < 262144:
                chunk = up.recv(65536)
                if not chunk:
                    break
                buf += chunk
            if b"\r\n\r\n" not in buf:
                self.connection.sendall(buf)
                return

            raw_head, _, rest = buf.partition(b"\r\n\r\n")
            lines = raw_head.split(b"\r\n")
            status = lines[0]
            kept = []
            for ln in lines[1:]:
                low = ln.lower()
                if low.startswith(b"x-frame-options"):
                    continue
                if low.startswith(b"content-security-policy"):
                    continue
                kept.append(ln)
            self.connection.sendall(
                status + b"\r\n" + b"\r\n".join(kept) + b"\r\n\r\n" + rest
            )
            self.close_connection = True

            if b" 101 " in status:
                self._pipe_both(up)
            else:
                while True:
                    d = up.recv(65536)
                    if not d:
                        break
                    self.connection.sendall(d)
        except Exception:
            pass
        finally:
            try:
                up.close()
            except Exception:
                pass

    def _pipe_both(self, up):
        cli = self.connection

        def down():
            try:
                while True:
                    d = up.recv(65536)
                    if not d:
                        break
                    cli.sendall(d)
            except Exception:
                pass
            finally:
                try:
                    cli.shutdown(socket.SHUT_WR)
                except Exception:
                    pass

        t = threading.Thread(target=down, daemon=True)
        t.start()
        try:
            while True:
                d = cli.recv(65536)
                if not d:
                    break
                up.sendall(d)
        except Exception:
            pass
        t.join(timeout=2)

    do_GET = _forward
    do_POST = _forward
    do_PUT = _forward
    do_DELETE = _forward
    do_PATCH = _forward
    do_OPTIONS = _forward
    do_HEAD = _forward


# --------------------------------------------------------------------------
# 面板服务
# --------------------------------------------------------------------------
class PanelHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "QQBotPanel/1.0"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def do_GET(self):
        u = urlparse(self.path)
        path = u.path
        try:
            if path in ("/", "/index.html"):
                html = open(os.path.join(BASE, "index.html"), "rb").read()
                self._send(200, html, "text/html; charset=utf-8")
            elif path == "/favicon.ico":
                ico = os.path.join(BASE, "assets", "bot.ico")
                if os.path.isfile(ico):
                    self._send(200, open(ico, "rb").read(), "image/x-icon")
                else:
                    self._send(404, b"")
            elif path == "/api/status":
                force = parse_qs(u.query).get("force")
                self._send(200, json.dumps(get_status(bool(force)), ensure_ascii=False))
            elif path == "/api/logs":
                q = parse_qs(u.query)
                txt = get_logs(q.get("svc", ["astrbot"])[0], q.get("lines", ["150"])[0])
                self._send(200, json.dumps({"text": txt}, ensure_ascii=False))
            elif path == "/api/ping":
                self._send(200, json.dumps({"ok": True}))
            elif path == "/api/qr":
                mt = parse_qs(u.query).get("m", [""])[0]
                try:
                    mt = int(mt)
                except Exception:
                    mt = None
                img = fetch_qr(mt)
                if img:
                    self._send(200, img, "image/png")
                else:
                    self._send(404, b"", "image/png")
            elif path == "/api/qr/refresh":
                info = refresh_qr()
                self._send(200, json.dumps({"ok": bool(info), "info": info}, ensure_ascii=False))
            elif path == "/api/local-log":
                self._send(200, json.dumps({"text": ssh_log_tail(4000)}, ensure_ascii=False))
            else:
                self._send(404, json.dumps({"error": "not found"}))
        except Exception as e:
            self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))

    def do_POST(self):
        u = urlparse(self.path)
        try:
            if u.path == "/api/quit":
                # 先把响应发回去，再异步收尾，避免浏览器只看到连接被重置
                self._send(200, json.dumps({"ok": True, "msg": "面板已退出，SSH 隧道已断开"}))
                self.close_connection = True
                threading.Thread(target=_shutdown, daemon=True).start()
            elif u.path == "/api/tunnel/restart":
                ok = restart_tunnel()
                self._send(200, json.dumps({"ok": bool(ok)}, ensure_ascii=False))
            else:
                self._send(404, json.dumps({"error": "not found"}))
        except Exception as e:
            self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))


def _shutdown():
    time.sleep(0.5)
    log("收到退出指令，正在断开隧道")
    stop_tunnel()
    os._exit(0)


def serve():
    panel = ThreadingHTTPServer(("127.0.0.1", PANEL_PORT), PanelHandler)
    panel.daemon_threads = True
    threading.Thread(target=panel.serve_forever, daemon=True).start()

    try:
        proxy = ThreadingHTTPServer(("127.0.0.1", PROXY_PORT), ProxyHandler)
        proxy.daemon_threads = True
        threading.Thread(target=proxy.serve_forever, daemon=True).start()
    except Exception as e:
        log("SnowLuma 反代启动失败（端口 %d）：%s" % (PROXY_PORT, e))

    return panel


def main():
    print()
    print("  =========================================")
    print("        QQ Bot 控制台  ·  Local Panel")
    print("  =========================================")
    print()
    log("服务器：%s" % CFG["host"])
    log("启动模式：%s" % ("控制台窗口" if HAS_CONSOLE else "无窗口后台"))

    if port_open(PANEL_PORT):
        log("面板已在运行，直接打开浏览器")
        if not NO_BROWSER:
            webbrowser.open("http://127.0.0.1:%d/" % PANEL_PORT)
        time.sleep(1.5)
        return

    ok = start_tunnel()
    if not ok:
        log("隧道未建立，面板仍会启动（界面会显示未连接）")
    else:
        log("隧道就绪：%s" % " / ".join(str(p) for p, _ in FORWARDS))

    serve()
    threading.Thread(target=tunnel_watchdog, daemon=True, name="tunnel-watchdog").start()
    url = "http://127.0.0.1:%d/" % PANEL_PORT
    log("面板地址：%s" % url)
    print()
    print("  ---------------------------------------------------")
    if HAS_CONSOLE:
        print("   关闭本窗口即可断开面板与 SSH 隧道")
    else:
        print("   无窗口模式运行中，点面板右上角「关闭面板」断开隧道")
    print("  ---------------------------------------------------")
    print()
    if not NO_BROWSER:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        stop_tunnel()


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        d = get_status(force=True)
        print(json.dumps({k: d.get(k) for k in ("error", "sys", "mem", "bot", "link", "llm", "versions")},
                         ensure_ascii=False, indent=2))
        sys.exit(0)
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        # 无窗口模式下没人看得到控制台，异常一律落到本地日志
        import traceback

        tb = traceback.format_exc()
        try:
            with open(PANEL_LOG, "a", encoding="utf-8") as f:
                f.write("\n[%s] 启动/运行失败\n%s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), tb))
        except Exception:
            pass
        raise
