"""把 tools/emulator/hook_mtop.js 挂到模拟器里的天猫精灵 App 上，打印抓到的 mtop 报文。

用法：
    python tools\\emulator\\run_hook.py            # attach 到已运行的 App
    python tools\\emulator\\run_hook.py --spawn    # 冷启动并 hook

输出同时写到 ``%TEMP%\\tg_app\\hook.log``，方便另开窗口操作 GUI 后再回看。
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

import frida

PKG = "com.alibaba.ailabs.tg"
HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "hook_mtop.js"
LOG = Path(os.environ.get("TEMP", ".")) / "tg_app" / "hook.log"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1:27042")
    ap.add_argument("--spawn", action="store_true")
    args = ap.parse_args()

    LOG.parent.mkdir(parents=True, exist_ok=True)
    log = LOG.open("a", encoding="utf-8", buffering=1)

    def emit(text: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        line = f"[{stamp}] {text}"
        print(line, flush=True)
        log.write(line + "\n")

    device = frida.get_device_manager().add_remote_device(args.host)
    if args.spawn:
        pid = device.spawn([PKG])
        session = device.attach(pid)
        device.resume(pid)
        # 冷启动时先让 JVM 起来，否则脚本里 Java 桥还没注入
        time.sleep(2.0)
        emit(f"spawn 并 resume {PKG} (pid={pid})")
    else:
        target = None
        for proc in device.enumerate_processes():
            if proc.name == PKG or PKG in proc.name:
                target = proc
                break
        if not target:
            emit(f"没找到 {PKG} 进程，请先在模拟器里启动 App")
            return 1
        emit(f"attach 到 {target.name} (pid={target.pid})")
        session = device.attach(target.pid)

    script = session.create_script(SCRIPT.read_text(encoding="utf-8"))

    def on_message(message, data):  # noqa: ANN001
        if message.get("type") == "send":
            emit(str(message.get("payload")))
        else:
            emit(str(message))

    script.on("message", on_message)
    script.load()
    emit("hook 已加载，等待 App 发起 mtop 请求…（Ctrl+C 结束）")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        emit("结束")
    return 0


if __name__ == "__main__":
    sys.exit(main())
