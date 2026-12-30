#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""在模拟器导出的内存块里找某个关键字的上下文，用于从 App 运行时内存里取 token。

用法:
    python tools/emulator/scan_mem.py hit.bin authInfo --offset 12374600 --before 2000 --after 4000
"""
from __future__ import annotations

import argparse
import re
import sys

PAT = re.compile(rb"[\x20-\x7e]{6,}")


def show(d: bytes, lo: int, hi: int) -> None:
    w = d[lo:hi]
    for m in PAT.finditer(w):
        print("%9d | %s" % (lo + m.start(), m.group().decode("ascii", "replace")[:300]))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("keyword", nargs="?", default="authInfo")
    ap.add_argument("--offset", type=int, default=-1)
    ap.add_argument("--before", type=int, default=2000)
    ap.add_argument("--after", type=int, default=4000)
    ap.add_argument("--max-hits", type=int, default=3)
    args = ap.parse_args()
    d = open(args.path, "rb").read()
    print("size=%d" % len(d))
    if args.offset >= 0:
        lo = max(0, args.offset - args.before)
        hi = min(len(d), args.offset + args.after)
        show(d, lo, hi)
        return 0
    kw = args.keyword.encode()
    hits = [m.start() for m in re.finditer(kw, d)][: args.max_hits]
    print("hits=%d" % len(hits))
    for off in hits:
        print("\n=== offset %d ===" % off)
        show(d, max(0, off - args.before), min(len(d), off + args.after))
    return 0


if __name__ == "__main__":
    sys.exit(main())
