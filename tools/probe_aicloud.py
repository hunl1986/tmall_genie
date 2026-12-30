"""用有效的淘宝网页会话，逐支探测 aicloud 侧链路，定位 501303 的成因。

用法：python tools\\probe_aicloud.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_live_readonly import load_auth_info, load_package  # noqa: E402
from probe_control import parse_cookie_file  # noqa: E402

TEMP = Path(os.environ.get("TEMP", ".")) / "tg_app"
LIGHT = {"devId": "rWxNQTK6QSB2H1CH2ZkX000000", "skillId": "515", "productKey": "a1ekuemVuot"}
AC = {"devId": "rgNe53zNBXXB6gfZypqH000000", "skillId": "515", "productKey": "a15LpbZ3H3b"}


async def show(client, title: str, api: str, data: dict) -> dict:
    try:
        result = await client.call(api, data, need_session=True)
    except Exception as err:  # noqa: BLE001
        print(f"[{title}] 异常：{err}")
        return {}
    ret = (result.get("ret") or [""])[0]
    body = result.get("data")
    print(f"[{title}] {ret}")
    if isinstance(body, dict):
        brief = {k: body[k] for k in ("msgCode", "msgInfo", "statusCode", "traceId") if k in body}
        if brief:
            print(f"        {brief}")
        model = body.get("model")
        if isinstance(model, dict):
            print(f"        model keys: {list(model)[:12]}")
            return model
        return body
    return {}


async def main() -> int:
    load_package()
    api = sys.modules["tg.api"]
    auth_info = load_auth_info(TEMP / "authinfo.json")
    jar = parse_cookie_file(TEMP / "fx_cookie2.txt")
    print(f"cookie {len(jar)} 项，authInfo.isAuthenticated={auth_info.get('isAuthenticated')}")

    import aiohttp

    async with aiohttp.ClientSession() as session:
        client = api.MtopClient(session, cookies=jar)
        client.set_auth_info(auth_info)
        ai = client.auth_info_string()

        # 1. 重新换一份 authInfo（网页会话在场时可能给出可用版本）
        fresh = await show(client, "auth.getAuthInfo", "mtop.alibaba.aicloud.auth.getAuthInfo", {})
        if fresh:
            print(f"        新 authInfo keys={list(fresh)[:10]} isAuthenticated={fresh.get('isAuthenticated')}")
            if fresh.get("accessToken"):
                client.set_auth_info(fresh)
                ai = client.auth_info_string()
                print("        已切换到新 authInfo")

        # 2. aicloud 侧用户识别
        await show(
            client,
            "getInfoByAuthInfo",
            "mtop.alibaba.aicloud.common.getInfoByAuthInfo",
            {"module": "iot", "func": "getDeviceListBySkillId", "args": json.dumps([515])},
        )

        # 3. 控制面板定义（element 语义来源）
        panel = await show(
            client,
            "getLatestControlPanel",
            "mtop.alibaba.aicloud.iot.getLatestControlPanel",
            {**LIGHT, "authInfo": ai},
        )
        if panel:
            text = json.dumps(panel, ensure_ascii=False)
            print(f"        面板片段：{text[:600]}")

        # 4. 正式控制：三种 params 变体
        variants = {
            "action+attribute+value": {"action": "TurnOn", "attribute": "powerstate", "value": "on"},
            "powerstate": {"powerstate": "on"},
            "TurnOn": {"TurnOn": ""},
        }
        for name, payload in variants.items():
            await show(
                client,
                f"deviceControl[{name}]",
                "mtop.alibaba.aicloud.iot.deviceControl",
                {
                    "authInfo": ai,
                    "devId": LIGHT["devId"],
                    "skillId": LIGHT["skillId"],
                    "params": json.dumps(payload, separators=(",", ":")),
                },
            )

        # 5. 带 extensions 的控制（H5 element 通道用的字段）
        await show(
            client,
            "deviceControl[+extensions]",
            "mtop.alibaba.aicloud.iot.deviceControl",
            {
                "authInfo": ai,
                "devId": AC["devId"],
                "skillId": AC["skillId"],
                "params": json.dumps(
                    {"action": "SetTemperature", "attribute": "temperature", "value": "26"},
                    separators=(",", ":"),
                ),
                "extensions": json.dumps({"parentDevId": ""}, separators=(",", ":")),
            },
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
