#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""从本机 Firefox 的 cookies.sqlite 里导出淘宝/天猫 Cookie 头。

用法:
    python tools/firefox_cookies.py --out "%TEMP%\\tg_app\\fx_cookie.txt"
"""
from __future__ import annotations

import argparse
import glob
import os
import shutil
import sqlite3
import sys
import tempfile

KEYS = [
    "cookie2", "cookie17", "_tb_token_", "_m_h5_tk", "_m_h5_tk_enc", "sgcookie", "unb", "_cc_",
    "tracknick", "lgc", "cna", "t", "xlly_s", "isg", "tfstk", "thw", "skt", "csg", "_nk_", "cookie1",
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="", help="Firefox profile 目录，默认自动找最新的")
    ap.add_argument("--out", default="", help="输出 cookie 头文件")
    args = ap.parse_args()

    if args.profile:
        prof = args.profile
    else:
        cands = [p for p in glob.glob(os.path.join(os.environ["APPDATA"], "Mozilla", "Firefox", "Profiles", "*"))
                 if os.path.exists(os.path.join(p, "cookies.sqlite"))]
        if not cands:
            print("没找到 Firefox cookies.sqlite")
            return 1
        prof = max(cands, key=lambda p: os.path.getmtime(os.path.join(p, "cookies.sqlite")))
    print("profile:", prof)

    tmpdir = tempfile.mkdtemp(prefix="fx_ck_")
    for suffix in ("", "-wal", "-shm"):
        src = os.path.join(prof, "cookies.sqlite" + suffix)
        if os.path.exists(src):
            shutil.copyfile(src, os.path.join(tmpdir, "cookies.sqlite" + suffix))
    con = sqlite3.connect(os.path.join(tmpdir, "cookies.sqlite"))
    rows = con.execute(
        "select host,name,value,path,expiry,creationTime from moz_cookies where host like '%taobao%' or host like '%tmall%' "
        "or host like '%alibaba%' order by creationTime"
    ).fetchall()
    con.close()
    picked: dict[str, str] = {}
    for host, name, value, path, expiry, created in rows:
        v = (value or "").strip()
        if not v or v == "empty":
            continue
        print("  %-24s %-14s %s" % (host, name, v[:60] + ("..." if len(v) > 60 else "")))
        # 同名多域：保留创建时间最新的那条（rows 已按 creationTime 升序，后写覆盖先写）
        picked[name] = v
    header = "; ".join("%s=%s" % (k, v) for k, v in picked.items())
    print("\n可用 %d 项" % len(picked))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(header)
        print("已写入", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
