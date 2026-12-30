# -*- coding: utf-8 -*-
"""取本机浏览器的淘宝风控票（x5sec）并组装成可直接粘贴的会话票据串.

和集成里 `custom_components/tmall_genie/browser_cookie.py` 用的是**同一份逻辑**，
这里只是命令行外壳，方便在没有 HA 界面的地方（比如先手工验证）取一次票。
注意：浏览器的 `cna`（设备号）会被剔除——设备指纹始终用集成自己那套 utdid。

用法：
    python tools\\get_x5sec.py              # 读 Firefox/Chrome/Edge，打印 + 复制整套 Cookie
    python tools\\get_x5sec.py --x5-only    # 只复制 x5sec=<值>
    python tools\\get_x5sec.py --json       # 打印结构化信息（来源、签发时间、项数）
    python tools\\get_x5sec.py --no-clip    # 只打印，不写剪贴板
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODULE = ROOT / "custom_components" / "tmall_genie" / "browser_cookie.py"


def load_module():
    spec = importlib.util.spec_from_file_location("tg_browser_cookie", MODULE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--x5-only", action="store_true", help="只复制 x5sec=<值>")
    ap.add_argument("--json", action="store_true", help="输出结构化信息")
    ap.add_argument("--no-clip", action="store_true", help="不写剪贴板")
    args = ap.parse_args()

    bc = load_module()
    jar, note = bc.collect_taobao_cookies()
    if not jar or not jar.get("x5sec"):
        print(bc.describe(jar, note) or "没找到浏览器 Cookie")
        print("先在浏览器里登录淘宝并完成一次滑块验证，再重跑本脚本。")
        return 2

    issued = bc.x5sec_issued_at(jar.get("x5sec", ""))
    full = bc.cookie_string(jar)
    payload = f"x5sec={jar['x5sec']}" if args.x5_only else full

    if args.json:
        print(
            json.dumps(
                {
                    "found": True,
                    "source": note,
                    "items": list(jar),
                    "x5sec_len": len(jar["x5sec"]),
                    "issued": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(issued))
                    if issued
                    else None,
                    "age_minutes": round((time.time() - issued) / 60, 1) if issued else None,
                    "fresh": bc.is_fresh(jar),
                    "cookie": full,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    print(bc.describe(jar, note))
    print("Cookie 项：", ", ".join(jar))
    if args.no_clip:
        print(payload)
        return 0
    try:
        subprocess.run(["clip"], input=payload, text=True, check=True, capture_output=True)
        print("已复制到剪贴板 → 粘到集成「Cookie」框（或 x5sec 那一栏）")
    except (OSError, subprocess.CalledProcessError):
        print("复制失败，可手动用下面的内容：")
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
