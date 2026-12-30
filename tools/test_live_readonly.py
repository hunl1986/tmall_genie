"""用真实 authInfo 验证集成的只读链路（设备列表 + 设备档案）。

用法：python tools\\test_live_readonly.py [authinfo.json 路径]

authInfo 取自模拟器内存（见 README「模拟器路线」），文件里可以是 authInfo 本体，
也可以是 ``{"model": {...}}`` 这类包一层的响应。仅做只读调用，不触发任何控制。
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "custom_components" / "tmall_genie"


def load_package() -> types.ModuleType:
    """把集成目录包成模块 ``tg`` 再导入，避免 shadow 标准库."""
    pkg = types.ModuleType("tg")
    pkg.__path__ = [str(PKG)]
    sys.modules["tg"] = pkg
    for name in ("const", "api"):
        spec = importlib.util.spec_from_file_location(f"tg.{name}", PKG / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[f"tg.{name}"] = module
        spec.loader.exec_module(module)
    return pkg


def load_auth_info(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    while isinstance(data, dict) and isinstance(data.get("data"), dict):
        data = data["data"]
    if isinstance(data, dict) and isinstance(data.get("model"), dict):
        data = data["model"]
    return data


async def read_all(api, auth_info: dict) -> bool:
    import aiohttp

    async with aiohttp.ClientSession() as session:
        client = api.MtopClient(session)
        client.set_auth_info(auth_info)
        print(f"[OK] authInfo 载入，accessToken={auth_info['accessToken'][:12]}…")

        devices = await client.list_devices()
        print(f"[{'OK' if devices else 'FAIL'}] 设备列表：{len(devices)} 台")
        for dev in devices:
            print(
                "     - {alias} / {dev_id} / devTypeEn={dev_type} / online={online}".format(
                    alias=dev.get("alias") or dev.get("devName"),
                    dev_id=dev.get("devId"),
                    dev_type=dev.get("devTypeEn"),
                    online=dev.get("onlineState"),
                )
            )
        if not devices:
            return False

        ok = 0
        for dev in devices[:3]:
            dev_id = dev.get("devId")
            skill_id = (dev.get("extra") or {}).get("skillId")
            try:
                detail = await client.device_detail(dev_id, skill_id)
            except Exception as err:  # noqa: BLE001 - 探测脚本，打印即可
                print(f"[FAIL] 档案 {dev.get('alias')}：{err}")
                continue
            if detail:
                ok += 1
            print(
                "[{}] 档案 {}：properties={}".format(
                    "OK" if detail else "FAIL",
                    dev.get("alias"),
                    detail.get("properties"),
                )
            )
        return ok > 0


async def main(path: Path) -> int:
    load_package()
    api = sys.modules["tg.api"]
    auth_info = load_auth_info(path)
    if not auth_info.get("accessToken"):
        print("[FAIL] 文件里没有 accessToken")
        return 1
    passed = await read_all(api, auth_info)
    print("=" * 40)
    print("只读链路验证通过" if passed else "只读链路验证失败")
    return 0 if passed else 1


if __name__ == "__main__":
    default = Path(os.environ.get("TEMP", ".")) / "tg_app" / "authinfo.json"
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else default
    if not target.exists():
        print(f"[FAIL] 找不到 authInfo 文件：{target}")
        raise SystemExit(1)
    raise SystemExit(asyncio.run(main(target)))
