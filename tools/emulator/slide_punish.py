"""尝试通过淘宝/天猫风控的「向右滑动验证」滑块。

设计要点（针对风控轨迹模型）：
- 用 `input motionevent DOWN/MOVE/UP` 注入，事件之间保留真实间隔；
- 轨迹带轻微上凸弧度（人手按在屏幕上滑动时会有弧度）+ 亚像素抖动；
- 先慢后快再收尾减速，末端做一次小回弹；
- 支持先点一下「点击框体重试」重置页面。

用法：
    python slide_punish.py --reset --arc 10 --duration 1.05
"""
from __future__ import annotations

import argparse
import math
import random
import subprocess
import sys
import time

ADB = r"C:\leidian\LDPlayer14\adb.exe"
SERIAL = "127.0.0.1:5555"


def adb(*args: str) -> None:
    subprocess.run([ADB, "-s", SERIAL, *args], capture_output=True, timeout=60)


def human_speed(t: float) -> float:
    """0..1 进度 -> 0..1 速度权重（前段加速、中段匀速、末段减速）"""
    if t < 0.18:
        return 0.45 + 1.6 * t
    if t < 0.75:
        return 1.0
    return max(0.35, 1.0 - (t - 0.75) / 0.25 * 0.65)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", nargs=2, type=int, default=[190, 1212])
    ap.add_argument("--end", nargs=2, type=int, default=[972, 1212])
    ap.add_argument("--duration", type=float, default=1.05)
    ap.add_argument("--steps", type=int, default=42)
    ap.add_argument("--arc", type=float, default=10.0)
    ap.add_argument("--reset", action="store_true", help="先点一下错误框重置")
    a = ap.parse_args()

    if a.reset:
        adb("shell", "input tap 540 1240")
        time.sleep(1.6)

    x0, y0 = a.start
    x1, y1 = a.end

    adb("shell", f"input motionevent DOWN {x0} {y0}")
    time.sleep(random.uniform(0.09, 0.18))

    # 预生成归一化进度点（速度权重积分 -> 时间戳）
    weights = []
    for i in range(1, a.steps + 1):
        t = i / a.steps
        weights.append(human_speed(t))
    total = sum(weights)

    cursor = 0.0
    for i, w in enumerate(weights, start=1):
        t = i / a.steps
        cursor += w / total
        p = min(1.0, cursor)
        x = int(round(x0 + (x1 - x0) * p)) + random.randint(-1, 1)
        # 上凸弧 + 抖动
        arc = -a.arc * math.sin(math.pi * p)
        y = int(round(y0 + (y1 - y0) * p + arc)) + random.randint(-1, 1)
        adb("shell", f"input motionevent MOVE {x} {y}")
        time.sleep(a.duration / a.steps * random.uniform(0.7, 1.4))

    # 末端微小回弹（真人松手前的修正）
    back = random.randint(3, 8)
    time.sleep(random.uniform(0.04, 0.09))
    adb("shell", f"input motionevent MOVE {x1 - back} {y1 + random.randint(-1, 1)}")
    time.sleep(random.uniform(0.05, 0.1))
    adb("shell", f"input motionevent UP {x1 - back} {y1}")
    print(f"drag {x0},{y0} -> {x1},{y1} arc={a.arc} dur={a.duration} steps={a.steps}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
