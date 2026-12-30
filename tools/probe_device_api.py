#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""用集成的 MtopClient 直接试 aicloud 设备接口，比较不同 appKey / 参数的返回码。

用法:
    python tools/probe_device_api.py --cookie "%TEMP%\\tg_app\\fx_cookie.txt" --authinfo "%TEMP%\\tg_app\\authinfo.json"
"""
from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
PKG_DIR = os.path.abspath(os.path.join(HERE, "..", "custom_components", "tmall_genie"))


def load_api() -> types.ModuleType:
    pkg = types.ModuleType("tg")
    pkg.__path__ = [PKG_DIR]  # type: ignore[attr-defined]
    sys.modules["tg"] = pkg
    for name in ("const", "api"):
        spec = importlib.util.spec_from_file_location("tg." + name, os.path.join(PKG_DIR, name + ".py"))
        mod = importlib.util.module_from_spec(spec)
        sys.modules["tg." + name] = mod
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return sys.modules["tg.api"]


async def probe(api, cookie, authinfo, dev_id, light_key):
    import aiohttp

    cookies = api.parse_cookie_string(open(cookie, encoding="utf-8").read().strip()) if cookie else {}
    ai = json.load(open(authinfo, encoding="utf-8"))
    ai_s = json.dumps(ai, separators=(",", ":"), ensure_ascii=False)

    tests = [
        ("mtop.alibaba.aicloud.device.getstatus", {"authInfo": ai_s, "uuid": dev_id}),
        ("mtop.alibaba.aicloud.device.getProductInfo", {"authInfo": ai_s, "uuid": dev_id}),
        ("mtop.alibaba.aicloud.device.getListDeviceBaseInfoWithStatus", {"authInfo": ai_s, "uuidList": [dev_id]}),
        ("mtop.alibaba.aicloud.iot.getUserDeviceList", {"authInfo": ai_s, "userId": ai.get("userId", "")}),
        ("mtop.alibaba.aicloud.iot.deviceControl",
         {"authInfo": ai_s, "devId": dev_id, "params": json.dumps(light_key), "skillId": "515"}),
    ]
    async with aiohttp.ClientSession() as session:
        for appkey in ("12574478", "23699722"):
            client = api.MtopClient(session, cookies=dict(cookies), appkey=appkey)
            client.auth_info = ai
            print("\n##### appKey", appkey)
            for name, payload in tests:
                try:
                    r = await client.call(name, payload, need_session=True)
                    print("  OK   %-56s %s" % (name.split(".")[-1], json.dumps(r, ensure_ascii=False)[:260]))
                except api.TmallGenieError as err:
                    print("  FAIL %-56s %s" % (name.split(".")[-1], getattr(err, "ret", "")[:120]))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cookie", default="")
    ap.add_argument("--authinfo", required=True)
    ap.add_argument("--dev", default="rWxNQTK6QSB2H1CH2ZkX000000")
    args = ap.parse_args()
    api = load_api()
    asyncio.run(probe(api, args.cookie, args.authinfo, args.dev, {"powerstate": "on"}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
