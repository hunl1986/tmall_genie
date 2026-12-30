"""通过 /dev/input/eventX 注入原始多点触控事件（绕过 input 命令，轨迹连续、可控）。

坐标映射：雷电模拟器（Android 14，竖屏 1080x1920）的触屏设备为 event4，
ABS_MT_POSITION_X 范围 0..1919 对应**屏幕 Y**，ABS_MT_POSITION_Y 范围 0..1079 对应**屏幕 X**。

用法：
    python touch_inject.py --device /dev/input/event4 tap 540 1770
    python touch_inject.py --device /dev/input/event4 drag 185 1212 985 1212 --duration 1.2
"""
from __future__ import annotations

import argparse
import math
import os
import random
import struct
import subprocess
import sys
import time

ADB = r"C:\leidian\LDPlayer14\adb.exe"
SERIAL = "127.0.0.1:5555"

EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
SYN_REPORT = 0
BTN_TOUCH = 330
ABS_MT_SLOT = 47
ABS_MT_POSITION_X = 53
ABS_MT_POSITION_Y = 54
ABS_MT_TRACKING_ID = 57
ABS_MT_PRESSURE = 58

# input_event: long sec, long usec, u16 type, u16 code, s32 value
FMT = "llHHi"
SIZE = struct.calcsize(FMT)

SCREEN_W, SCREEN_H = 1080, 1920
ABS_W, ABS_H = 1920, 1080


def _abs(sx: int, sy: int) -> tuple[int, int]:
    """屏幕坐标 -> 设备坐标（竖屏面板旋转了 90°）"""
    ax = int(round(sy / SCREEN_H * ABS_W))
    ay = int(round(sx / SCREEN_W * ABS_H))
    return max(0, min(ABS_W, ax)), max(0, min(ABS_H, ay))


class EvWriter:
    def __init__(self) -> None:
        self.buf = bytearray()
        self.t = time.time()

    def ev(self, etype: int, code: int, value: int, t: float | None = None) -> None:
        if t is None:
            t = self.t
        sec = int(t)
        usec = int((t - sec) * 1_000_000)
        self.buf += struct.pack(FMT, sec, usec, etype, code, value)

    def sync(self, t: float | None = None) -> None:
        self.ev(EV_SYN, SYN_REPORT, 0, t)

    def down(self, sx: int, sy: int, tid: int = 4321) -> None:
        ax, ay = _abs(sx, sy)
        self.ev(EV_ABS, ABS_MT_SLOT, 0)
        self.ev(EV_ABS, ABS_MT_TRACKING_ID, tid)
        self.ev(EV_ABS, ABS_MT_POSITION_X, ax)
        self.ev(EV_ABS, ABS_MT_POSITION_Y, ay)
        self.ev(EV_ABS, ABS_MT_PRESSURE, 2)
        self.ev(EV_KEY, BTN_TOUCH, 1)
        self.sync()

    def move(self, sx: int, sy: int) -> None:
        ax, ay = _abs(sx, sy)
        self.ev(EV_ABS, ABS_MT_POSITION_X, ax)
        self.ev(EV_ABS, ABS_MT_POSITION_Y, ay)
        self.sync()

    def up(self, sx: int, sy: int) -> None:
        ax, ay = _abs(sx, sy)
        self.ev(EV_ABS, ABS_MT_POSITION_X, ax)
        self.ev(EV_ABS, ABS_MT_POSITION_Y, ay)
        self.ev(EV_ABS, ABS_MT_PRESSURE, 0)
        self.ev(EV_ABS, ABS_MT_TRACKING_ID, -1)
        self.ev(EV_KEY, BTN_TOUCH, 0)
        self.sync()


def push_and_cat(buf: bytes, device: str, local: str = os.path.join(os.environ.get("TEMP", "."), "tg_touch.bin")) -> None:
    with open(local, "wb") as f:
        f.write(buf)
    subprocess.run([ADB, "-s", SERIAL, "push", local, "/data/local/tmp/touch.bin"], capture_output=True, timeout=60)
    p = subprocess.run(
        [ADB, "-s", SERIAL, "shell", f"su -c 'cat /data/local/tmp/touch.bin > {device}'"],
        capture_output=True,
        timeout=120,
    )
    if p.returncode != 0:
        sys.stderr.write(p.stderr.decode("utf-8", "replace"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--device", default="/dev/input/event4")
    sub = ap.add_subparsers(dest="cmd", required=True)

    t = sub.add_parser("tap")
    t.add_argument("x", type=int)
    t.add_argument("y", type=int)

    d = sub.add_parser("drag")
    d.add_argument("x1", type=int)
    d.add_argument("y1", type=int)
    d.add_argument("x2", type=int)
    d.add_argument("y2", type=int)
    d.add_argument("--duration", type=float, default=1.1)
    d.add_argument("--steps", type=int, default=28)
    d.add_argument("--linear", action="store_true")

    a = ap.parse_args()
    w = EvWriter()

    if a.cmd == "tap":
        w.down(a.x, a.y)
        w.t = w.t + 0.08
        w.up(a.x, a.y)
        push_and_cat(bytes(w.buf), a.device)
        print(f"tap {a.x},{a.y} abs={_abs(a.x, a.y)}")
        return 0

    x1, y1, x2, y2 = a.x1, a.y1, a.x2, a.y2
    w.down(x1, y1)
    for i in range(1, a.steps + 1):
        p = i / a.steps if a.linear else 0.5 - 0.5 * math.cos(math.pi * i / a.steps)
        x = int(x1 + (x2 - x1) * p) + random.randint(-1, 1)
        y = int(y1 + (y2 - y1) * p) + random.randint(-2, 2)
        w.t = w.t + a.duration / a.steps * random.uniform(0.85, 1.15)
        w.move(x, y)
    w.t = w.t + 0.06
    w.up(x2, y2)
    push_and_cat(bytes(w.buf), a.device)
    print(f"drag {x1},{y1} -> {x2},{y2}, events={len(w.buf)//SIZE}, bytes={len(w.buf)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
