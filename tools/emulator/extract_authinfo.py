#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""从内存块里把 mtop 请求 URL 里的 data 参数（含 authInfo）抠出来。

用法:
    python tools/emulator/extract_authinfo.py hit.bin --offset 12374600 --out authinfo.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse

PRINTABLE = re.compile(rb"[\x21-\x7e]{40,}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--offset", type=int, default=12374600)
    ap.add_argument("--out", default="")
    ap.add_argument("--key", default="authInfo")
    args = ap.parse_args()
    d = open(args.path, "rb").read()

    # 找包含 "data=" + key 的那段可打印字符串
    best = None
    for m in PRINTABLE.finditer(d):
        s = m.group().decode("ascii", "replace")
        if "data=" in s and urllib.parse.quote(args.key) in s:
            if best is None or len(s) > len(best):
                best = s
    if not best:
        print("没有找到包含 %s 的 data 字符串" % args.key)
        return 1
    print("URL 长度 %d" % len(best))
    print(best[:160] + " ...")
    q = urllib.parse.urlparse(best).query
    params = urllib.parse.parse_qs(q)
    data = params.get("data", [""])[0]
    print("\ndata 前 300 字：\n" + data[:300])
    try:
        j = json.loads(data)
    except Exception as e:  # noqa: BLE001
        print("data 不是 JSON: %s" % e)
        return 1
    print("\ndata 键:", list(j.keys()))
    inner = j.get(args.key)
    if isinstance(inner, str):
        try:
            ij = json.loads(inner)
        except Exception:  # noqa: BLE001
            ij = None
        if ij is not None:
            print("\n%s(JSON) 键: %s" % (args.key, list(ij.keys())))
            for k, v in ij.items():
                sv = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
                print("  %-14s %s" % (k, sv[:80] + ("..." if len(sv) > 80 else "")))
            if args.out:
                with open(args.out, "w", encoding="utf-8") as f:
                    json.dump(ij, f, ensure_ascii=False, indent=2)
                print("\n已写入 %s" % args.out)
        else:
            print("\n%s = %s" % (args.key, inner[:200]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
