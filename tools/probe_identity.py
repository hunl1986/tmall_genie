"""诊断 aicloud 侧是否认可手上的 authInfo（501303 的根因定位）。

用法：python tools\\probe_identity.py
"""
from __future__ import annotations

import asyncio
import copy
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_live_readonly import load_auth_info, load_package  # noqa: E402
from probe_control import parse_cookie_file  # noqa: E402

TEMP = Path(os.environ.get("TEMP", ".")) / "tg_app"
LIGHT = {"devId": "rWxNQTK6QSB2H1CH2ZkX000000", "skillId": "515"}
PARAMS = {"action": "TurnOn", "attribute": "powerstate", "value": "on"}


def report(tag: str, result: dict) -> dict:
    body = result.get("data") or {}
    ret = (result.get("ret") or [""])[0]
    print(f"[{tag}] {ret} | msgCode={body.get('msgCode')} msgInfo={body.get('msgInfo')}")
    return body if isinstance(body, dict) else {}


async def main() -> int:
    load_package()
    api = sys.modules["tg.api"]
    auth_info = load_auth_info(TEMP / "authinfo.json")
    jar = parse_cookie_file(TEMP / "fx_cookie2.txt")

    import aiohttp

    async with aiohttp.ClientSession() as session:
        client = api.MtopClient(session, cookies=jar)
        client.set_auth_info(auth_info)
        ai = client.auth_info_string()
        print(f"authInfo.userId={auth_info.get('userId')} "
              f"isAuthenticated={auth_info.get('isAuthenticated')} "
              f"deviceIds={auth_info.get('deviceIds')}")

        result = await client.call(
            "mtop.alibaba.aicloud.common.getInfoByAuthInfo",
            {
                "module": "iot",
                "func": "getDeviceListBySkillId",
                "args": json.dumps([515]),
                "authInfo": ai,
            },
            need_session=True,
        )
        body = report("getInfoByAuthInfo", result)
        model = body.get("model")
        if model:
            print("   model:", json.dumps(model, ensure_ascii=False)[:400])

        result = await client.call(
            "mtop.alibaba.aicloud.user.refreshtoken", {"authInfo": ai}, need_session=True
        )
        body = report("refreshtoken", result)
        model = body.get("model") or {}
        token = model.get("token") or model.get("accessToken")
        print(f"   新 token: {(token or '(无)')[:24]} expire={model.get('expireTime')}")

        if token:
            new_auth = copy.deepcopy(auth_info)
            new_auth["accessToken"] = token
            new_auth["isAuthenticated"] = True
            client.set_auth_info(new_auth)
            result = await client.call(
                "mtop.alibaba.aicloud.iot.deviceControl",
                {
                    "authInfo": client.auth_info_string(),
                    **LIGHT,
                    "params": json.dumps(PARAMS, separators=(",", ":")),
                },
                need_session=True,
            )
            report("deviceControl(刷新后的 token)", result)

            result = await client.call(
                "mtop.alibaba.aicloud.common.getInfoByAuthInfo",
                {
                    "module": "iot",
                    "func": "getDeviceListBySkillId",
                    "args": json.dumps([515]),
                    "authInfo": client.auth_info_string(),
                },
                need_session=True,
            )
            report("getInfoByAuthInfo(刷新后)", result)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
