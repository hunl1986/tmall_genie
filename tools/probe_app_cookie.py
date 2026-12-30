#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""用天猫精灵 App（模拟器）里导出的 WebView Cookie 去调 mtop，验证 App 登录态能否复用到 HA 集成。

用法:
    python tools/probe_app_cookie.py --cookie "%TEMP%\\tg_app\\cookie.txt"
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

APPKEY = "23699722"
UA = (
    "Mozilla/5.0 (Linux; Android 14; zh-CN; 22021211RC Build/UKQ1.230917.001; wv) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Version/4.0 Chrome/116.0.0.0 Mobile Safari/537.36 AliApp(TmallGenie/8.28.0) ttid=23699722@baichuan_android_8.28.0"
)
H5 = "https://h5api.m.taobao.com/h5/{api}/{v}/"


class Session:
    def __init__(self, cookie_header: str):
        self.cookies = {}
        for part in cookie_header.split(";"):
            part = part.strip()
            if not part or "=" not in part:
                continue
            k, v = part.split("=", 1)
            self.cookies[k.strip()] = v.strip()

    def header(self) -> str:
        return "; ".join("%s=%s" % (k, v) for k, v in self.cookies.items())

    def token(self) -> str:
        return self.cookies.get("_m_h5_tk", "").split("_")[0]

    def absorb(self, set_cookie_list) -> None:
        for sc in set_cookie_list:
            first = sc.split(";")[0]
            if "=" in first:
                k, v = first.split("=", 1)
                self.cookies[k.strip()] = v.strip()

    def call(self, api: str, data=None, v: str = "1.0", appkey: str = APPKEY):
        t = str(int(time.time() * 1000))
        d = json.dumps(data, separators=(",", ":"), ensure_ascii=False) if data is not None else "{}"
        sign = hashlib.md5(("%s&%s&%s&%s" % (self.token(), t, appkey, d)).encode()).hexdigest()
        q = {
            "jsv": "2.7.2",
            "appKey": appkey,
            "t": t,
            "sign": sign,
            "api": api,
            "v": v,
            "type": "originaljson",
            "dataType": "json",
            "H5Request": "true",
            "AntiCreep": "true",
            "AntiFlood": "true",
            "data": d,
        }
        url = H5.format(api=api, v=v) + "?" + urllib.parse.urlencode(q)
        req = urllib.request.Request(url)
        req.add_header("User-Agent", UA)
        req.add_header("Referer", "https://h5.m.taobao.com/")
        req.add_header("Cookie", self.header())
        try:
            r = urllib.request.urlopen(req, timeout=25)
            self.absorb(r.headers.get_all("Set-Cookie") or [])
            return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            self.absorb(e.headers.get_all("Set-Cookie") or [])
            return e.code, e.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            return 0, "ERR %s" % e

    def call2(self, api: str, data=None, v: str = "1.0"):
        """两次握手：第一次拿 _m_h5_tk，第二次带签名。"""
        s1, b1 = self.call(api, data, v)
        s2, b2 = self.call(api, data, v)
        return (s1, b1), (s2, b2)


def brief(txt: str, n: int = 400) -> str:
    return txt.replace("\n", " ")[:n]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cookie", required=True)
    args = ap.parse_args()
    with open(args.cookie, encoding="utf-8") as f:
        s = Session(f.read().strip())
    print("cookie 项数:", len(s.cookies), "| 有 _m_h5_tk:", bool(s.token()))

    cases = [
        ("mtop.alibaba.aicloud.auth.getAuthInfo", {"tbId": "", "nick": "", "utdId": "x", "bizType": "AILABS", "appType": "ANDROID"}, "1.0"),
        ("mtop.alibaba.aicloud.auth.getAuthInfo", {"bizType": "AILABS", "appType": "ANDROID"}, "2.0"),
        ("mtop.alibaba.aicloud.family.getdevicelistfromframily", {"groupId": ""}, "1.0"),
        ("mtop.alibaba.aicloud.family.getroomlist", {}, "1.0"),
    ]
    for api, data, v in cases:
        (s1, b1), (s2, b2) = s.call2(api, data, v)
        print("\n==", api, v)
        print("   #1", s1, brief(b1, 260))
        print("   #2", s2, brief(b2, 420))
    print("\n最终 cookie:", {k: v[:24] for k, v in s.cookies.items() if k in ("_m_h5_tk", "_m_h5_tk_enc", "cookie2", "sgcookie")})
    return 0


if __name__ == "__main__":
    sys.exit(main())
