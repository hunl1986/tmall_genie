"""取设备控制面板定义（getLatestControlPanel），拿到真实的 element 语义。

用法：python tools\\probe_panel.py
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
DEVICES = [
    ("灯", "rWxNQTK6QSB2H1CH2ZkX000000", "a1ekuemVuot"),
    ("空调", "rgNe53zNBXXB6gfZypqH000000", "a15LpbZ3H3b"),
]


def brief(obj, depth=0, max_depth=3):
    """压缩打印面板结构."""
    pad = "  " * depth
    if isinstance(obj, dict):
        for key, value in list(obj.items())[:20]:
            if isinstance(value, (dict, list)) and depth < max_depth:
                print(f"{pad}{key}:")
                brief(value, depth + 1, max_depth)
            else:
                text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
                print(f"{pad}{key}: {text[:160]}")
    elif isinstance(obj, list):
        print(f"{pad}[{len(obj)} 项]")
        for item in obj[:6]:
            brief(item, depth + 1, max_depth)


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

        for alias, dev_id, pk in DEVICES:
            print(f"\n===== {alias} 面板 =====")
            payload = {
                "deviceInfo": json.dumps({"devId": dev_id, "skillId": "515"}, separators=(",", ":")),
                "deviceId": dev_id,
                "productKey": pk,
                "environment": 2,
                "authInfo": ai,
            }
            try:
                result = await client.call(
                    "mtop.alibaba.aicloud.iot.getLatestControlPanel",
                    payload,
                    need_session=True,
                )
            except Exception as err:  # noqa: BLE001
                print(f"[FAIL] {err}")
                continue
            print("[ret]", (result.get("ret") or [""])[0])
            data = result.get("data") or {}
            if isinstance(data, dict) and (data.get("msgCode") or data.get("msgInfo")):
                print("[msg]", data.get("msgCode"), data.get("msgInfo"))
            model = data.get("model") if isinstance(data, dict) else None
            if model:
                out = TEMP / f"panel_{dev_id}.json"
                out.write_text(json.dumps(model, ensure_ascii=False, indent=1), encoding="utf-8")
                print(f"[已保存] {out}")
                brief(model)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
