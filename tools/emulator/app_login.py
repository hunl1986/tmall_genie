#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""在 PC 上直接跑集成里的 mtop 客户端，复现「短信登录 → 取 authInfo → 拉设备」链路。

它只加载 custom_components/tmall_genie/{const,api}.py（这两个文件不依赖 Home Assistant），
所以不需要装 HA 就能验证协议。

示例：
    # 1) 发验证码
    python tools/emulator/app_login.py --mobile 13800138000 --send
    # 2) 用收到的验证码登录，并把 cookie 存下来
    python tools/emulator/app_login.py --mobile 13800138000 --code 123456 --save-cookies "%TEMP%\\tg_app\\pc_cookie.txt"
    # 3) 复用 cookie，试试 authInfo 与设备列表
    python tools/emulator/app_login.py --load-cookies "%TEMP%\\tg_app\\pc_cookie.txt" --authinfo "%TEMP%\\tg_app\\authinfo.json" --devices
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
PKG_DIR = os.path.abspath(os.path.join(HERE, "..", "..", "custom_components", "tmall_genie"))


def load_plugin() -> types.ModuleType:
    """把 const.py / api.py 当子模块加载，绕开 __init__.py 对 HA 的依赖."""
    pkg = types.ModuleType("tg")
    pkg.__path__ = [PKG_DIR]  # type: ignore[attr-defined]
    sys.modules["tg"] = pkg
    for name in ("const", "api"):
        spec = importlib.util.spec_from_file_location("tg." + name, os.path.join(PKG_DIR, name + ".py"))
        mod = importlib.util.module_from_spec(spec)
        sys.modules["tg." + name] = mod
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return sys.modules["tg.api"]


async def run(args) -> int:
    api = load_plugin()
    import aiohttp

    cookies = {}
    if args.load_cookies and os.path.exists(args.load_cookies):
        with open(args.load_cookies, encoding="utf-8") as f:
            cookies = api.parse_cookie_string(f.read().strip())
        print("载入 cookie %d 项" % len(cookies))

    async with aiohttp.ClientSession() as session:
        client = api.MtopClient(session, cookies=cookies)
        if args.authinfo:
            with open(args.authinfo, encoding="utf-8") as f:
                info = client.set_auth_info(f.read())
            print("authInfo 已载入: %s" % list(info.keys()))

        if args.send:
            try:
                data = await client.sms_send(args.mobile)
                print("短信已发送:", json.dumps(data, ensure_ascii=False)[:300])
                if data.get("smsSid"):
                    print("smsSid =", data["smsSid"])
            except api.NeedVerify as err:
                print("需要风控验证:", err, "| denied:", err.denied, "| punish:", err.url)
                return 2
            except api.TmallGenieError as err:
                print("发码失败:", err, "| ret:", getattr(err, "ret", ""))
                return 1

        if args.code:
            try:
                res = await client.sms_login(args.mobile, args.code, sms_sid=args.sms_sid or None)
                print("登录成功:", json.dumps(res, ensure_ascii=False)[:400])
            except api.NeedVerify as err:
                print("登录被风控:", err, "| denied:", err.denied, "| punish:", err.url)
                return 2
            except api.TmallGenieError as err:
                print("登录失败:", err, "| ret:", getattr(err, "ret", ""))
                return 1

        if args.save_cookies:
            with open(args.save_cookies, "w", encoding="utf-8") as f:
                f.write(api.cookie_to_string(client.cookies))
            print("cookie 已存到", args.save_cookies)

        if args.check:
            try:
                r = await client.check_login()
                print("check_login:", json.dumps(r, ensure_ascii=False)[:300])
            except api.TmallGenieError as err:
                print("check_login 失败:", err, "| ret:", getattr(err, "ret", ""))

        if args.get_authinfo:
            try:
                r = await client.get_auth_info()
                print("getAuthInfo 成功:", json.dumps(r, ensure_ascii=False)[:500])
            except api.TmallGenieError as err:
                print("getAuthInfo 失败:", err, "| ret:", getattr(err, "ret", ""))

        if args.devices:
            try:
                devs = await client.list_devices()
                print("设备 %d 台:" % len(devs))
                for d in devs:
                    print("  - %s | %s | %s | %s" % (
                        d.get("alias") or d.get("devName"), d.get("devType") or d.get("deviceType"),
                        d.get("devId") or d.get("uuid"), d.get("onlineState") or d.get("status")))
            except api.TmallGenieError as err:
                print("拉设备失败:", err, "| ret:", getattr(err, "ret", ""))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mobile", default="")
    ap.add_argument("--send", action="store_true")
    ap.add_argument("--code", default="")
    ap.add_argument("--sms-sid", default="")
    ap.add_argument("--authinfo", default="")
    ap.add_argument("--load-cookies", default="")
    ap.add_argument("--save-cookies", default="")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--get-authinfo", action="store_true")
    ap.add_argument("--devices", action="store_true")
    args = ap.parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    sys.exit(main())

