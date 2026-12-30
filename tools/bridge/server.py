# -*- coding: utf-8 -*-
"""天猫精灵「本地登录桥」：把雷电模拟器里的官方 App 变成一台登录机。

Home Assistant 的 tmall_genie 集成通过 HTTP 调用本服务，用户只需要在 HA 界面里
填手机号和验证码，剩下的（切页 / 填号 / 下发验证码 / 提交 / 自动过滑块 / 抓 authInfo）
全部由本服务在模拟器里完成——不需要再手工抓包、粘贴 Cookie 或 authInfo。

启动：
    python tools\\bridge\\server.py                # 默认 0.0.0.0:8765
    python tools\\bridge\\server.py --port 8765 --token mysecret

接口：
    GET  /ping                      → {"ok": true, "app_running": ..., "logged_in": ...}
    POST /login/sms    {"mobile": "13xxxxxxxxx"}        → 下发短信验证码
    POST /login/sms/verify  {"code": "123456"}          → 提交验证码（自动过滑块）→ 返回 authInfo
    POST /login/password {"mobile": "...", "password": "..."} → 密码登录 → 返回 authInfo
    POST /authinfo                  → 直接抓当前已登录 App 的 authInfo

「自动过滑块」用的是实测能过风控的拟人轨迹（带弧度、先慢后快再减速、末端小回弹），
参数与 tools\\emulator\\slide_punish.py 保持一致。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
EMU = HERE.parent / "emulator"
TMP = Path(os.environ.get("TEMP", "/tmp")) / "tg_app"

sys.path.insert(0, str(EMU))
import android_ui as ui  # noqa: E402

ADB = r"C:\leidian\LDPlayer14\adb.exe"
SERIAL = "127.0.0.1:5555"
PYTHON = sys.executable
TOKEN = ""
LOCK = threading.Lock()

HOME_MARKS = ("全部设备", "精灵家", "我的")
SLIDER_MARKS = ("向右滑动", "拖动下方滑块", "安全验证")


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def adb(*args: str) -> str:
    out = subprocess.run([ADB, "-s", SERIAL, *args], capture_output=True, text=True, timeout=120)
    return (out.stdout or "") + (out.stderr or "")


def ensure_device() -> None:
    adb("connect", SERIAL)
    for _ in range(20):
        if "1" in adb("shell", "getprop sys.boot_completed"):
            return
        time.sleep(3)
    raise RuntimeError("模拟器没就绪，请先打开雷电模拟器")


def app_pid() -> str:
    return adb("shell", "pidof com.alibaba.ailabs.tg").strip()


def start_app() -> None:
    adb("shell", "am start -n com.alibaba.ailabs.tg/.splash.WelcomeActivity")
    time.sleep(12)


def dump() -> str:
    nodes = ui.dump_nodes()
    return "\n".join(n.get("text", "") + " " + n.get("desc", "") for n in nodes)


def wait_for(marks, timeout: int = 60) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        text = dump()
        if any(m in text for m in marks):
            return True
        time.sleep(3)
    return False


def tap_text(*texts: str, rid: str = "") -> bool:
    nodes = ui.dump_nodes()
    for node in nodes:
        if rid and node.get("id", "").endswith(rid):
            x, y = ui.center(node["bounds"])
            adb("shell", f"input tap {x} {y}")
            return True
        if not rid and any(t and t in (node.get("text", "") + node.get("desc", "")) for t in texts):
            x, y = ui.center(node["bounds"])
            adb("shell", f"input tap {x} {y}")
            return True
    return False


def handle_slider() -> bool:
    """检测并自动拖过滑块，返回是否真的出现过滑块."""
    text = dump()
    if not any(m in text for m in SLIDER_MARKS):
        return False
    log("检测到滑块，用拟人轨迹自动拖过")
    subprocess.run(
        [PYTHON, str(EMU / "slide_punish.py"), "--reset", "--arc", "12", "--duration", "1.05"],
        capture_output=True,
        timeout=180,
    )
    time.sleep(3)
    return True


def grab_authinfo() -> dict:
    out = TMP / "authinfo_bridge.json"
    if out.exists():
        out.unlink()
    log("从 App 内存抓 authInfo（通常 2-5 分钟）")
    proc = subprocess.run(
        [
            PYTHON,
            str(EMU / "grab_authinfo.py"),
            "--adb",
            ADB,
            "--serial",
            SERIAL,
            "--out",
            str(out),
            "--no-clipboard",
        ],
        capture_output=True,
        text=True,
        timeout=1800,
    )
    if proc.returncode != 0 or not out.exists():
        raise RuntimeError("抓 authInfo 失败：" + (proc.stdout or "")[-400:] + (proc.stderr or "")[-400:])
    return json.loads(out.read_text(encoding="utf-8"))


def sms_send(mobile: str) -> dict:
    ensure_device()
    if not app_pid():
        start_app()
    proc = subprocess.run(
        [PYTHON, str(EMU / "sms_login_step1.py"), mobile], capture_output=True, text=True, timeout=180
    )
    ok = proc.returncode == 0
    if not ok:
        raise RuntimeError("下发验证码失败：" + (proc.stdout + proc.stderr)[-400:])
    return {"ok": True, "mobile": mobile, "message": "验证码已下发，请在手机上查看"}


def sms_verify(code: str) -> dict:
    adb("shell", f'input text "{code}"')
    time.sleep(0.8)
    if not tap_text("登录", "确定", "下一步"):
        tap_text(rid="aliuser_login_login_btn")
    time.sleep(4)
    handle_slider()
    if not wait_for(HOME_MARKS, 75):
        # 再来一次滑块（有的机型会连弹两次）
        if handle_slider():
            wait_for(HOME_MARKS, 60)
    info = grab_authinfo()
    return {"ok": True, "authinfo": info}


def password_login(mobile: str, password: str) -> dict:
    ensure_device()
    if not app_pid():
        start_app()
    # 切到「密码登录」（App 是账号/密码 + 短信两个 tab）
    tap_text("密码登录", "账号密码登录", "账号/密码登录", "密码")
    time.sleep(2)
    nodes = ui.dump_nodes()
    for node in nodes:
        rid = node.get("id", "").split("/")[-1]
        if rid.endswith("mobile_et") and not node.get("text"):
            x, y = ui.center(node["bounds"])
            adb("shell", f"input tap {x} {y}")
            time.sleep(0.5)
            adb("shell", f'input text "{mobile}"')
            break
    nodes = ui.dump_nodes()
    for node in nodes:
        rid = node.get("id", "").split("/")[-1]
        if "password" in rid and "et" in rid:
            x, y = ui.center(node["bounds"])
            adb("shell", f"input tap {x} {y}")
            time.sleep(0.5)
            adb("shell", f'input text "{password}"')
            break
    tap_text("登录", "确定")
    time.sleep(4)
    handle_slider()
    if not wait_for(HOME_MARKS, 75):
        if handle_slider():
            wait_for(HOME_MARKS, 60)
    info = grab_authinfo()
    return {"ok": True, "authinfo": info}


def ping() -> dict:
    ensure_device()
    pid = app_pid()
    logged = False
    if pid:
        text = dump()
        logged = any(m in text for m in HOME_MARKS)
    return {"ok": True, "app_running": bool(pid), "logged_in": logged, "serial": SERIAL}


class Handler(BaseHTTPRequestHandler):
    server_version = "TmallGenieBridge/1.0"

    def _json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _auth_ok(self) -> bool:
        if not TOKEN:
            return True
        return self.headers.get("X-Bridge-Token", "") == TOKEN

    def log_message(self, fmt: str, *args) -> None:  # 简化日志
        log("%s %s" % (self.command, self.path))

    def do_GET(self) -> None:  # noqa: N802
        if self.path.startswith("/ping"):
            try:
                self._json(200, ping())
            except Exception as exc:  # noqa: BLE001
                self._json(500, {"ok": False, "error": str(exc)})
        else:
            self._json(404, {"ok": False, "error": "未知接口"})

    def do_POST(self) -> None:  # noqa: N802
        if not self._auth_ok():
            self._json(401, {"ok": False, "error": "桥令牌不正确"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8") if length else "{}"
        try:
            data = json.loads(raw or "{}")
        except json.JSONDecodeError:
            self._json(400, {"ok": False, "error": "请求体不是合法 JSON"})
            return

        with LOCK:
            try:
                if self.path.startswith("/login/sms/verify"):
                    self._json(200, sms_verify(str(data.get("code") or "")))
                elif self.path.startswith("/login/sms"):
                    self._json(200, sms_send(str(data.get("mobile") or "")))
                elif self.path.startswith("/login/password"):
                    self._json(
                        200,
                        password_login(str(data.get("mobile") or ""), str(data.get("password") or "")),
                    )
                elif self.path.startswith("/authinfo"):
                    self._json(200, {"ok": True, "authinfo": grab_authinfo()})
                else:
                    self._json(404, {"ok": False, "error": "未知接口"})
            except Exception as exc:  # noqa: BLE001
                log("出错：%r" % (exc,))
                self._json(500, {"ok": False, "error": str(exc)})


def main() -> None:
    global ADB, SERIAL, TOKEN
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--adb", default=ADB)
    ap.add_argument("--serial", default=SERIAL)
    ap.add_argument("--token", default="")
    args = ap.parse_args()
    ADB, SERIAL, TOKEN = args.adb, args.serial, args.token
    ui.ADB, ui.SERIAL = ADB, SERIAL
    TMP.mkdir(parents=True, exist_ok=True)
    log(f"本地登录桥已启动：http://{args.host}:{args.port}  设备 {SERIAL}")
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
