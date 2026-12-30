"""在走 SG 签名前，先用手上已有的会话各试一次控制。

用法：python tools\\probe_control.py

依次尝试两种 cookie 来源（都能配 authInfo 用），对「灯」下发 TurnOn：
1. Firefox 导出的淘宝会话（网页 SID）；
2. App 自己 WebView 里的 cookie（从模拟器数据目录取）。

每个来源先打 ``common.getInfoByAuthInfo`` 判会话是否有效，再打 ``iot.deviceControl``。
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_live_readonly import load_auth_info, load_package  # noqa: E402

TEMP = Path(os.environ.get("TEMP", ".")) / "tg_app"
AUTH = TEMP / "authinfo.json"
LIGHT = ("rWxNQTK6QSB2H1CH2ZkX000000", "515", "灯")


def parse_cookie_file(path: Path) -> dict[str, str]:
    """把 ``a=1; b=2`` 形式的 cookie 头拆成字典."""
    jar: dict[str, str] = {}
    if not path.exists():
        return jar
    for part in path.read_text(encoding="utf-8", errors="ignore").split(";"):
        part = part.strip()
        if not part or "=" not in part:
            continue
        name, value = part.split("=", 1)
        name = name.strip()
        if name and value:
            jar[name] = value
    return jar


async def probe(api, auth_info: dict, label: str, jar: dict[str, str]) -> bool:
    import aiohttp

    print(f"\n===== {label}（{len(jar)} 项 cookie）=====")
    async with aiohttp.ClientSession() as session:
        client = api.MtopClient(session, cookies=jar)
        client.set_auth_info(auth_info)

        try:
            info = await client.call(
                "mtop.alibaba.aicloud.common.getInfoByAuthInfo",
                {"authInfo": client.auth_info_string()},
                need_session=True,
            )
            ret = info.get("ret", [""])[0]
            data = info.get("data") or {}
            print(f"[会话] {ret}  nick={data.get('nick') or data.get('userNick')}")
            session_ok = "SUCCESS" in ret
        except Exception as err:  # noqa: BLE001
            print(f"[会话] 失败：{err}")
            session_ok = False

        dev_id, skill_id, alias = LIGHT
        # H5 里 params 的真实结构：{action, attribute, value}
        payload = {"action": "TurnOn", "attribute": "powerstate", "value": "on"}
        print(f"[控制] {alias} {payload} …")
        try:
            result = await client.call(
                "mtop.alibaba.aicloud.iot.deviceControl",
                {
                    "authInfo": client.auth_info_string(),
                    "devId": dev_id,
                    "params": json.dumps(payload, separators=(",", ":")),
                    "skillId": skill_id,
                },
                need_session=True,
            )
            ret = result.get("ret", [""])[0]
            body = result.get("data") or {}
            print(f"[控制] ret={ret}")
            print(f"[控制] msgCode={body.get('msgCode')} msgInfo={body.get('msgInfo')}"
                  f" statusCode={body.get('statusCode')}")
            return "SUCCESS" in ret
        except Exception as err:  # noqa: BLE001
            print(f"[控制] 失败：{err}")
            return session_ok and False


async def main() -> int:
    load_package()
    api = sys.modules["tg.api"]
    if not AUTH.exists():
        print(f"[FAIL] 找不到 {AUTH}")
        return 1
    auth_info = load_auth_info(AUTH)

    sources = [
        ("Firefox 淘宝会话", TEMP / "fx_cookie2.txt"),
        ("App WebView 会话", TEMP / "cookie.txt"),
    ]
    for label, path in sources:
        jar = parse_cookie_file(path)
        if not jar:
            print(f"\n===== {label} ====\n[跳过] 没有 {path}")
            continue
        if await probe(api, auth_info, label, jar):
            print("\n>>> 该来源可以控制，无需 SG 签名")
            return 0
    print("\n>>> 两种会话都不可控，需要走 App 的 SG 签名")
    return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
