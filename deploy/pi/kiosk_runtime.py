#!/usr/bin/env python3
"""Unprivileged kiosk runtime. Never receives or logs a student credential."""
from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

WAIT_PAGE = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>青卷学生终端</title><style>body{font:24px sans-serif;padding:32px;
line-height:1.7;background:#f5f8fc;color:#172e46}button{font:inherit;padding:12px}</style>
<h1>青卷学生终端</h1><p id="s">正在连接课堂服务，请稍候……</p>
<p>设备已启动。网络恢复后将自动进入课堂。</p><button onclick="check()">重试连接</button>
<script>let busy=false;async function check(){if(busy)return;busy=true;try{
let r=await fetch('/status',{cache:'no-store'}),j=await r.json();
if(j.ready){location.replace(j.url);return}
document.querySelector('#s').textContent='暂时无法连接课堂服务，正在自动重试。';
}catch(e){}finally{busy=false}}check();setInterval(check,3000)</script></html>'''


def load(path: Path) -> dict:
    value = json.loads(path.read_text())
    parsed = urllib.parse.urlsplit(value["url"])
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or parsed.query or parsed.fragment):
        raise RuntimeError("Kiosk URL must be a public HTTPS page without credentials")
    if value["inputMode"] not in {"native", "xwayland"}:
        raise RuntimeError("Invalid recorded input mode")
    return value


def disable_profile_password_saving(profile: Path) -> None:
    """Dedicated kiosk profile only; never modify the system keyring/policies."""
    default = profile/"Default"
    default.mkdir(parents=True, exist_ok=True, mode=0o700)
    default.chmod(0o700)
    preferences = default/"Preferences"
    if preferences.is_symlink():
        raise RuntimeError("Kiosk profile preferences must not be a symbolic link")
    value = json.loads(preferences.read_text()) if preferences.exists() else {}
    value["credentials_enable_service"] = False
    value["credentials_enable_autosignin"] = False
    value.setdefault("profile", {})["password_manager_enabled"] = False
    temporary = default/"Preferences.qingjuan-next"
    temporary.write_text(json.dumps(value))
    temporary.chmod(0o600)
    os.replace(temporary, preferences)


def browser(config: dict) -> int:
    url = config["url"]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            if self.path == "/":
                body, mime = WAIT_PAGE.encode(), "text/html; charset=utf-8"
            elif self.path == "/status":
                ready = False
                try:
                    request = urllib.request.Request(url, headers={"User-Agent": "Qingjuan-kiosk-startup"})
                    with urllib.request.urlopen(request, timeout=4) as response:
                        ready = response.status == 200 and "text/html" in response.headers.get("Content-Type", "")
                except Exception:
                    pass
                body, mime = json.dumps({"ready": ready, "url": url if ready else ""}).encode(), "application/json"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

    # Only the public cold-start gate is local. It stores no cookies, credentials,
    # answers or service worker. It never refreshes a page after cloud navigation.
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    profile = Path(config["profile"])
    profile.mkdir(parents=True, exist_ok=True, mode=0o700)
    profile.chmod(0o700)
    disable_profile_password_saving(profile)
    environment = dict(os.environ)
    flags = ["/usr/bin/chromium", "--kiosk", "--no-first-run", "--no-default-browser-check",
             "--noerrdialogs", "--force-renderer-accessibility", "--password-store=basic",
             "--disable-save-password-bubble",
             "--user-data-dir=" + str(profile)]
    if config["inputMode"] == "native":
        environment.pop("GTK_IM_MODULE", None)
        environment.pop("QT_IM_MODULE", None)
        flags += ["--ozone-platform=wayland", "--enable-wayland-ime", "--wayland-text-input-version=3"]
    else:
        environment.update({"GDK_BACKEND": "x11", "GTK_IM_MODULE": "fcitx", "XMODIFIERS": "@im=fcitx"})
        flags += ["--ozone-platform=x11"]
    debug = os.environ.get("QINGJUAN_PI_DEBUG_PORT", "")
    if debug:
        if not debug.isascii() or not debug.isdigit() or not 1024 <= int(debug) <= 65535:
            raise RuntimeError("Invalid temporary loopback-only debug port")
        flags += ["--remote-debugging-address=127.0.0.1", "--remote-debugging-port=" + debug]
    # Every browser start waits for network confirmation, as specified for this
    # terminal. Never infer readiness from Chromium's internal cache directories.
    flags.append("http://127.0.0.1:" + str(server.server_port) + "/")
    process = subprocess.Popen(flags, env=environment)

    def stop(_signum, _frame):
        if process.poll() is None:
            process.terminate()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        return process.wait()
    finally:
        server.shutdown()
        server.server_close()


def input_processes(config: dict) -> int:
    # Squeekboard and Fcitx must not compete for the same input-method seat.
    subprocess.run(["pkill", "-u", str(os.getuid()), "-x", "squeekboard"], check=False)
    environment = dict(os.environ)
    environment["XMODIFIERS"] = "@im=fcitx"
    fcitx = subprocess.Popen(["/usr/bin/fcitx5", "--replace", "--disable=cloudpinyin"], env=environment)
    time.sleep(1)
    if config["inputMode"] == "native":
        # Do not use --auto: that would acquire input-method-v2 as well. This is
        # an acceptance candidate; touch-only show/hide and candidate selection
        # must pass on the physical screen before native mode is accepted.
        command = ["/usr/bin/wvkbd-mobintl"]
    else:
        environment.update({"GDK_BACKEND": "x11", "GTK_IM_MODULE": "fcitx"})
        command = ["/usr/bin/onboard"]
    keyboard = subprocess.Popen(command, env=environment)
    stopping = False

    def stop(_signum, _frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        while not stopping and fcitx.poll() is None and keyboard.poll() is None:
            time.sleep(0.3)
        if not stopping:
            for name, process in (("fcitx5", fcitx), ("on-screen-keyboard", keyboard)):
                code = process.poll()
                if code is not None:
                    print("Qingjuan input component exited: component=" + name + " exitCode=" + str(code),
                          file=sys.stderr, flush=True)
        return 0 if stopping else 1
    finally:
        for process in (keyboard, fcitx):
            if process.poll() is None:
                process.terminate()
        for process in (keyboard, fcitx):
            try:
                process.wait(timeout=4)
            except subprocess.TimeoutExpired:
                process.kill()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["browser", "input"])
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    config = load(args.config)
    return browser(config) if args.command == "browser" else input_processes(config)


if __name__ == "__main__":
    raise SystemExit(main())
