#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""从模拟器里天猫精灵 App 的运行时内存抓取 authInfo（全自动）。

流程（对应 README「模拟器路线」）：
1. adb 连模拟器，拿 App 主进程 pid；
2. 推 memchunks.sh 上去，root 下按 16MB 分块扫关键字 ``isAuthenticated``；
3. 逐块拉回 PC（纯 ASCII 临时目录），在本地找 ``authInfo`` 的 JSON；
4. 导出到 ``%TEMP%\\tg_app\\authinfo.json``，可选复制到剪贴板；
5. 清理设备上的分块文件。

用法：
    python tools\\emulator\\grab_authinfo.py                 # 默认 127.0.0.1:5555
    python tools\\emulator\\grab_authinfo.py --serial emulator-5554 --keep-chunks
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ADB_DEFAULT = r"C:\leidian\LDPlayer14\adb.exe"
PKG = "com.alibaba.ailabs.tg"
TMP = Path(os.environ.get("TEMP", ".")) / "tg_app"

AUTH_RE = re.compile(r'"accessToken"\s*:\s*"[^"]{20,}"')


def run(adb: str, serial: str, *args: str, timeout: int = 180) -> str:
    cmd = [adb, "-s", serial, *args]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as err:
        print(f"[warn] {' '.join(cmd)} 超时（{timeout}s），拿到部分输出")
        out = err.stdout or ""
        return out if isinstance(out, str) else out.decode("utf-8", "ignore")
    if proc.returncode != 0 and "adb" in (proc.stderr or "").lower():
        print(f"[warn] {' '.join(cmd)} -> {proc.stderr.strip()}")
    return (proc.stdout or "") + (proc.stderr or "")


def shell(adb: str, serial: str, command: str, *, root: bool = False, timeout: int = 180) -> str:
    if root:
        command = f'su -c "{command}"'
    return run(adb, serial, "shell", command, timeout=timeout)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--adb", default=ADB_DEFAULT)
    ap.add_argument("--serial", default="127.0.0.1:5555")
    ap.add_argument("--chunk-mb", type=int, default=16)
    ap.add_argument("--keep-chunks", action="store_true")
    ap.add_argument("--out", default=str(TMP / "authinfo.json"))
    ap.add_argument("--no-clipboard", action="store_true")
    args = ap.parse_args()

    adb, serial = args.adb, args.serial
    if not Path(adb).exists():
        print(f"[FAIL] 找不到 adb：{adb}")
        return 1
    TMP.mkdir(parents=True, exist_ok=True)

    devices = run(adb, serial, "devices")
    online = any(
        line.split("\t")[0].strip() == serial and line.rstrip().endswith("device")
        for line in devices.splitlines()[1:]
        if line.strip()
    )
    if not online:
        print(f"[FAIL] 模拟器没连上，请先执行 adb connect {serial}")
        return 1

    pid_text = shell(adb, serial, f"pidof {PKG}").strip()
    if not pid_text or not re.fullmatch(r"\d+", pid_text.split()[0]):
        print(f"[FAIL] {PKG} 没在运行，请先在模拟器里打开天猫精灵并登录")
        return 1
    pid = pid_text.split()[0]
    print(f"[OK] App 主进程 pid={pid}")

    # 推分块脚本
    here = Path(__file__).resolve().parent
    script = here / "memchunks.sh"
    if script.exists():
        run(adb, serial, "push", str(script), "/data/local/tmp/memchunks.sh")

    print(f"[*] 开始扫描内存（分块 {args.chunk_mb}MB，通常 2-5 分钟）")
    shell(
        adb,
        serial,
        f"sh /data/local/tmp/memchunks.sh {pid} isAuthenticated {args.chunk_mb}",
        root=True,
        timeout=1500,
    )
    listing = shell(adb, serial, "ls /data/local/tmp/mc_*.bin", root=True)
    chunks = sorted(
        (name.strip() for name in listing.splitlines() if name.strip().endswith(".bin")),
        key=lambda p: int(re.sub(r"\D", "", Path(p).stem) or 0),
    )
    if not chunks:
        print("[FAIL] 没有生成内存分块，可能是 root 没开或脚本没推上去")
        return 1
    print(f"[OK] 生成 {len(chunks)} 个分块")

    found: dict | None = None
    for remote in chunks:
        local = TMP / Path(remote).name
        run(adb, serial, "pull", remote, str(local), timeout=300)
        if not local.exists():
            continue
        text = local.read_text(encoding="utf-8", errors="ignore")
        for match in AUTH_RE.finditer(text):
            start = text.rfind("{", 0, match.start())
            if start < 0:
                continue
            depth = 0
            for idx in range(start, min(len(text), start + 4096)):
                if text[idx] == "{":
                    depth += 1
                elif text[idx] == "}":
                    depth -= 1
                    if depth == 0:
                        blob = text[start : idx + 1].replace('\\"', '"')
                        try:
                            data = json.loads(blob)
                        except ValueError:
                            break
                        if data.get("accessToken"):
                            found = data
                        break
            if found:
                break
        if found:
            break
        local.unlink(missing_ok=True)

    if not args.keep_chunks:
        for remote in chunks:
            shell(adb, serial, f"rm -f {remote}", root=True)
        for local in TMP.glob("mc_*.bin"):
            local.unlink(missing_ok=True)

    if not found:
        print("[FAIL] 没在内存里找到 authInfo，请确认 App 已登录（首页能看到设备）后重试")
        return 1

    out = Path(args.out)
    out.write_text(json.dumps(found, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[OK] authInfo 已导出：{out}")
    print(f"     userId={found.get('userId')}  accessToken={found['accessToken'][:12]}…")

    if not args.no_clipboard:
        try:
            subprocess.run(["clip"], input=out.read_text(encoding="utf-8"), text=True, check=False)
            print("[OK] 已复制到剪贴板，可直接粘贴到 Home Assistant 的「设备令牌（authInfo）」框")
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
