#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""用「模拟器里 App 运行时抠出来的 authInfo」去调 mtop 的 aicloud 接口，验证能否脱离 App 控制设备。

用法:
    python tools/probe_authinfo.py --cookie "%TEMP%\\tg_app\\cookie.txt" --authinfo "%TEMP%\\tg_app\\authinfo.json"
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
    "(KHTML, like Gecko) Version/4.0 Chrome/116.0.0.0 Mobile Safari/537.36 AliApp(TmallGenie/8.28.0) "
    "ttid=23699722@baichuan_android_8.28.0"
)
H5 = "https://h5api.m.taobao.com/h5/{api}/{v}/"


class Sess:
    def __init__(self, cookie_header: str):
        self.c = {}
        for part in cookie_header.split(";"):
            if "=" in part:
                k, v = part.strip().split("=", 1)
                self.c[k] = v

    def hdr(self) -> str:
        return "; ".join("%s=%s" % kv for kv in self.c.items())

    def absorb(self, scs) -> None:
        for sc in scs or []:
            f = sc.split(";")[0]
            if "=" in f:
                k, v = f.split("=", 1)
                self.c[k.strip()] = v.strip()

    def call(self, api: str, data=None, v: str = "1.0", appkey: str = APPKEY):
        t = str(int(time.time() * 1000))
        d = json.dumps(data, separators=(",", ":"), ensure_ascii=False) if data is not None else "{}"
        tk = self.c.get("_m_h5_tk", "").split("_")[0]
        sign = hashlib.md5(("%s&%s&%s&%s" % (tk, t, appkey, d)).encode()).hexdigest()
        q = {
            "jsv": "2.7.2", "appKey": appkey, "t": t, "sign": sign, "api": api, "v": v,
            "type": "originaljson", "dataType": "json", "H5Request": "true",
            "AntiCreep": "true", "AntiFlood": "true", "data": d,
        }
        url = H5.format(api=api, v=v) + "?" + urllib.parse.urlencode(q)
        req = urllib.request.Request(url)
        req.add_header("User-Agent", UA)
        req.add_header("Referer", "https://h5.m.taobao.com/")
        req.add_header("Cookie", self.hdr())
        try:
            r = urllib.request.urlopen(req, timeout=25)
            self.absorb(r.headers.get_all("Set-Cookie"))
            return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            self.absorb(e.headers.get_all("Set-Cookie"))
            return e.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            return "ERR %s" % e


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cookie", required=True)
    ap.add_argument("--authinfo", required=True)
    ap.add_argument("--toggle", default="", help="要试控制的 devId")
    args = ap.parse_args()
    with open(args.cookie, encoding="utf-8") as f:
        s = Sess(f.read().strip())
    ai = json.load(open(args.authinfo, encoding="utf-8"))
    ai_s = json.dumps(ai, separators=(",", ":"), ensure_ascii=False)

    cases = [
        ("mtop.alibaba.aicloud.iot.getUserDeviceList", {"authInfo": ai_s}, "1.0"),
        ("mtop.alibaba.aicloud.iot.getAllDevicesV3", {"authInfo": ai_s, "pageNo": 1, "pageSize": 50}, "1.0"),
        ("mtop.alibaba.aicloud.device.getListDeviceBaseInfoWithStatus", {"authInfo": ai_s}, "1.0"),
    ]
    for api, data, v in cases:
        b = s.call(api, data, v)          # 第一次：拿 token
        b = s.call(api, data, v)          # 第二次：带签名
        print("\n==", api)
        print("   ", b.replace("\n", " ")[:500])

    if args.toggle:
        payload = {
            "authInfo": ai_s,
            "devId": args.toggle,
            "action": "toggle",
            "request": json.dumps({"toggle": {}}, separators=(",", ":")),
        }
        b = s.call("mtop.alibaba.aicloud.iot.deviceControl", payload, "1.0")
        b = s.call("mtop.alibaba.aicloud.iot.deviceControl", payload, "1.0")
        print("\n== deviceControl toggle")
        print("   ", b.replace("\n", " ")[:500])
    return 0


if __name__ == "__main__":
    sys.exit(main())
