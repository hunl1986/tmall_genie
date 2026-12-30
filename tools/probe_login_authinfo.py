"""验证：用手机号+密码登录后，能否在纯 H5 通道拿到 authInfo。

用法：
    python tools\\probe_login_authinfo.py [手机号] [密码]

结论写入 stdout；同时把拿到的 cookie 存到 %TEMP%\\tg_app\\pc_cookie.txt。
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_live_readonly import load_package  # noqa: E402

TEMP = Path(os.environ.get("TEMP", ".")) / "tg_app"
MOBILE = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("TMALL_MOBILE", "13800138000")
PASSWORD = sys.argv[2] if len(sys.argv) > 2 else os.environ.get("TMALL_PASSWORD", "")

ACS_GATEWAY = "https://acs.m.taobao.com/h5/{api}/{version}/"


def sign(token: str, t: str, appkey: str, data: str) -> str:
    return hashlib.md5(f"{token}&{t}&{appkey}&{data}".encode()).hexdigest()


async def raw_call(session, client, api, data, *, gateway, extra_headers=None, version="1.0"):
    """绕开 MtopClient.call，按需换网关 / 加协议头。"""
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    timestamp = str(int(time.time() * 1000))
    params = {
        "jsv": "2.5.1",
        "appKey": client.appkey,
        "t": timestamp,
        "sign": sign(client.token, timestamp, client.appkey, payload),
        "api": api,
        "v": version,
        "type": "originaljson",
        "dataType": "json",
        "H5Request": "true",
        "data": payload,
    }
    headers = dict(client._headers())
    headers.update(extra_headers or {})
    url = gateway.format(api=api, version=version) + "?" + urlencode(params)
    async with session.get(url, headers=headers, cookies=client.cookies, timeout=30) as resp:
        client._merge_cookies(resp)
        text = await resp.text()
    try:
        return json.loads(text)
    except ValueError:
        return {"ret": [f"非JSON:{text[:80]}"]}


def brief(tag, result):
    ret = (result.get("ret") or [""])[0]
    data = result.get("data")
    extra = ""
    if isinstance(data, dict):
        keys = [k for k in ("msgCode", "msgInfo", "nick", "accessToken") if k in data]
        if keys:
            extra = " | " + str({k: data[k] for k in keys if k != "accessToken"})
    print(f"[{tag}] {ret}{extra}")
    return data if isinstance(data, dict) else {}


async def main() -> int:
    load_package()
    api = sys.modules["tg.api"]

    import aiohttp

    async with aiohttp.ClientSession() as session:
        client = api.MtopClient(session)
        print(f"== 1. 账号密码登录 {MOBILE} ==")
        try:
            body = await client.password_login(MOBILE, PASSWORD)
            print(f"[登录] 成功，nick={body.get('nick') or body.get('displayName')}")
        except Exception as err:  # noqa: BLE001
            print(f"[登录] 失败：{err}")
            return 1

        jar = client.cookies or {}
        print(f"[cookie] {len(jar)} 项，含 cookie2={'cookie2' in jar} unb={'unb' in jar} "
              f"_m_h5_tk={'有' if any(k.startswith('_m_h5_tk') for k in jar) else '无'}")
        (TEMP / "pc_cookie.txt").write_text(
            "; ".join(f"{k}={v}" for k, v in jar.items()), encoding="utf-8"
        )

        print("\n== 2. 试各种姿势取 authInfo ==")
        auth = {}
        try:
            auth = brief("a) h5 网关 · 1.0", await raw_call(
                session, client, "mtop.alibaba.aicloud.auth.getAuthInfo", {},
                gateway="https://h5api.m.taobao.com/h5/{api}/{version}/"))
        except Exception as err:  # noqa: BLE001
            print("[a] 异常", err)
        if not auth.get("accessToken"):
            auth = brief("b) acs 网关 · 1.0", await raw_call(
                session, client, "mtop.alibaba.aicloud.auth.getAuthInfo", {}, gateway=ACS_GATEWAY))
        if not auth.get("accessToken"):
            auth = brief("c) h5 + App 头", await raw_call(
                session, client, "mtop.alibaba.aicloud.auth.getAuthInfo", {},
                gateway="https://h5api.m.taobao.com/h5/{api}/{version}/",
                extra_headers={
                    "x-appkey": client.appkey,
                    "x-ttid": const.TTID,
                    "x-features": "27",
                    "x-requested-with": "XMLHttpRequest",
                }))
        if not auth.get("accessToken"):
            auth = brief("d) h5 · v2.0", await raw_call(
                session, client, "mtop.alibaba.aicloud.auth.getAuthInfo", {},
                gateway="https://h5api.m.taobao.com/h5/{api}/{version}/", version="2.0"))
        if not auth.get("accessToken"):
            auth = brief("e) h5 · 带 appName", await raw_call(
                session, client, "mtop.alibaba.aicloud.auth.getAuthInfo",
                {"appName": "天猫精灵", "appVersion": const.APP_VERSION},
                gateway="https://h5api.m.taobao.com/h5/{api}/{version}/"))

        got = bool(auth.get("accessToken"))
        print(f"\n>>> authInfo {'拿到了' if got else '拿不到'}")
        if got:
            (TEMP / "authinfo_web.json").write_text(
                json.dumps(auth, ensure_ascii=False, indent=1), encoding="utf-8")
            print("    已存", TEMP / "authinfo_web.json")
            return 0

        print("\n== 3. 会话有没有用：只带 session 不传 authInfo ==")
        brief("getUserDeviceList", await raw_call(
            session, client, "mtop.alibaba.aicloud.iot.getUserDeviceList", {},
            gateway="https://h5api.m.taobao.com/h5/{api}/{version}/"))
        brief("getAllDevicesV3(无 authInfo)", await raw_call(
            session, client, "mtop.alibaba.aicloud.iot.getAllDevicesV3",
            {"appInfo": json.dumps({"appName": "天猫精灵", "appVersion": const.APP_VERSION, "platform": "Android", "deviceModel": "PGT-AN10", "osVersion": "14"}, separators=(",", ":")), "params": "{}"},
            gateway="https://h5api.m.taobao.com/h5/{api}/{version}/"))
        return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

