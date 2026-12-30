#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""从模拟器里拉出来的天猫精灵 App 数据目录中挑选可复用的登录态。

用法:
    python dump_appdata.py --root %TEMP%\\tg_app\\com.alibaba.ailabs.tg --out cookie.txt

做的事:
1. 读 app_webview/Default/Cookies（Chromium SQLite），把所有 host_key 含 taobao/tmall/alibaba/alicdn
   的 cookie 打出来，并把"登录必需"的那几条拼成 Cookie 头写到 --out。
2. 读 shared_prefs/userinfo.xml、SharedInfoForMultiProc.xml，把 nick/sessionKey/key_sessionid
   等明文键列出来（sid/loginPhone 是 SG 密文，只显示前缀）。
3. 读 shared_prefs/DataStoreUtil.xml，把缓存的 mtop 设备列表/房间列表解析成摘要。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import xml.etree.ElementTree as ET

KEY_COOKIES = [
    "cookie2",
    "cookie17",
    "_tb_token_",
    "_m_h5_tk",
    "_m_h5_tk_enc",
    "sgcookie",
    "unb",
    "_cc_",
    "tracknick",
    "lgc",
    "cna",
    "t",
    "xlly_s",
    "isg",
    "tfstk",
    "3p",
    "thw",
    "uc1",
    "uc3",
    "uc4",
    "csg",
    "skt",
    "existShopCart",
]
HOST_HINT = re.compile(r"(taobao|tmall|alibaba|alicdn|aligenie|alipay)", re.I)


def read_cookies(root: str) -> list[tuple[str, str, str, str]]:
    db = os.path.join(root, "app_webview", "Default", "Cookies")
    if not os.path.exists(db):
        return []
    tmp = os.path.join(tempfile.gettempdir(), "tg_cookies_copy.db")
    shutil.copyfile(db, tmp)
    out = []
    con = sqlite3.connect("file:" + tmp + "?mode=ro", uri=True)
    try:
        for host, name, val, enc, path, exp in con.execute(
            "select host_key,name,value,encrypted_value,path,expires_utc from cookies"
        ):
            if not HOST_HINT.search(host or ""):
                continue
            if not val and enc:
                val = "<encrypted:%d bytes>" % len(enc)
            out.append((host, name, val, path))
    finally:
        con.close()
        os.unlink(tmp)
    return out


def read_prefs(root: str, name: str) -> dict:
    p = os.path.join(root, "shared_prefs", name)
    if not os.path.exists(p):
        return {}
    try:
        tree = ET.parse(p)
    except Exception:
        return {}
    d = {}
    for el in tree.getroot():
        k = el.get("name")
        if k is None:
            continue
        d[k] = el.get("value") if el.get("value") is not None else (el.text or "")
    return d


def device_summary(root: str) -> None:
    d = read_prefs(root, "DataStoreUtil.xml")
    best = None
    for k, v in d.items():
        if "getdevicelistfromframily" in v:
            try:
                j = json.loads(v)
            except Exception:
                continue
            devs = j.get("data", {}).get("model", {}).get("devices", [])
            if devs and (best is None or len(devs) > len(best)):
                best = devs
    if not best:
        print("  (没有找到缓存的设备列表)")
        return
    print("  缓存设备 %d 台：" % len(best))
    for x in best:
        print(
            "   - %s（%s） devId=%s productKey=%s zone=%s %s"
            % (
                x.get("alias"),
                x.get("devType") or x.get("deviceType"),
                x.get("devId"),
                x.get("productKey"),
                x.get("zone"),
                x.get("deviceStatus", {}).get("desc") or x.get("onlineState"),
            )
        )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, help="解包后的 com.alibaba.ailabs.tg 目录")
    ap.add_argument("--out", default="", help="把拼好的 Cookie 头写到这个文件")
    args = ap.parse_args()
    root = args.root

    print("[1] WebView Cookie")
    cks = read_cookies(root)
    if not cks:
        print("  (空)")
    for host, name, val, path in cks:
        show = val if len(val) <= 80 else val[:77] + "..."
        print("  %-22s %-14s %s" % (host, name, show))

    # 拼 Cookie 头：优先 .taobao.com 域，同名的取最长有效期
    pick = {}
    for host, name, val, path in cks:
        if name in KEY_COOKIES and not val.startswith("<encrypted"):
            if name not in pick or len(val) > len(pick[name]):
                pick[name] = val
    header = "; ".join("%s=%s" % (k, pick[k]) for k in KEY_COOKIES if k in pick)
    print("\n[2] Cookie 头 (%d 项)" % len(pick))
    print("  " + (header if header else "(无可用明文 cookie)"))

    print("\n[3] shared_prefs 关键键")
    ui = read_prefs(root, "userinfo.xml")
    for k in ("nick", "userId", "loginPhone", "sid", "oldsid", "sessionKey", "login_type",
              "loginTime", "sessionExpiredTime", "autoLoginToken"):
        if k in ui:
            v = ui[k]
            if k in ("sid", "oldsid", "loginPhone", "autoLoginToken") and len(v) > 24:
                v = v[:22] + "...(SG 密文)"
            print("  userinfo.%s = %s" % (k, v))
    mp = read_prefs(root, "SharedInfoForMultiProc.xml")
    for k, v in mp.items():
        if len(str(v)) < 200:
            print("  multiProc.%s = %s" % (k, v))

    print("\n[4] 缓存的设备列表")
    device_summary(root)

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(header)
        print("\nCookie 头已写入 %s" % args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
