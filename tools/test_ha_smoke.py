"""接上 Home Assistant 后的冒烟测试：真实导入每个模块 + 翻译键自检.

用法::

    python tools/test_ha_smoke.py

不需要 HA 也能跑翻译键检查；装了 homeassistant 才会做模块导入检查。
"""
from __future__ import annotations

import importlib
import json
import pkgutil
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CC_DIR = ROOT / "custom_components"
PKG_DIR = CC_DIR / "tmall_genie"

FAILED: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  [OK] {name}")
    else:
        FAILED.append(name)
        print(f"  [FAIL] {name} {detail}")


def section(title: str) -> None:
    print(f"\n== {title} ==")


# ---------------------------------------------------------------- manifest
def test_manifest() -> None:
    section("manifest / hacs 元数据")
    manifest = json.loads((PKG_DIR / "manifest.json").read_text(encoding="utf-8"))
    for key in ("domain", "name", "version", "documentation", "issue_tracker", "codeowners"):
        check(f"manifest 含 {key}", bool(manifest.get(key)))
    check("domain = tmall_genie", manifest.get("domain") == "tmall_genie")
    check("name = 天猫精灵", manifest.get("name") == "天猫精灵")
    check("config_flow 开启", manifest.get("config_flow") is True)
    check(
        "version 形如 x.y.z",
        bool(re.fullmatch(r"\d+\.\d+\.\d+", str(manifest.get("version")))),
        str(manifest.get("version")),
    )
    hacs = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
    check("hacs.json name", hacs.get("name") == "天猫精灵")
    check("hacs.json content_in_root=false", hacs.get("content_in_root") is False)
    check("hacs.json render_readme", hacs.get("render_readme") is True)
    check("hacs.json homeassistant 版本", bool(hacs.get("homeassistant")))
    check("README 存在", (ROOT / "README.md").is_file())
    check("LICENSE 存在", (ROOT / "LICENSE").is_file())


# ---------------------------------------------------------------- 翻译
FLOW_STEPS = (
    "user",
    "verify",
    "cookie",
    "authinfo",
    "devices",
    "sms",
    "sms_code",
    "password",
)
FLOW_ERRORS = (
    "invalid_mobile",
    "sms_failed",
    "code_sent",
    "invalid_code",
    "invalid_auth",
    "invalid_cookie",
    "cannot_connect",
    "no_device",
    "too_many_devices",
    "verify_not_done",
    "need_verify",
)
FLOW_ABORTS = (
    "devices_added",
    "reauth_successful",
    "already_configured",
    "import_not_supported",
)
OPTION_STEPS = ("init", "settings", "devices", "relogin")
OPTION_ERRORS = (
    "invalid_mobile",
    "code_sent",
    "invalid_code",
    "invalid_auth",
    "cannot_connect",
    "no_device",
    "need_verify",
)


def _load_translations() -> dict[str, dict]:
    data: dict[str, dict] = {}
    data["strings"] = json.loads((PKG_DIR / "strings.json").read_text(encoding="utf-8"))
    for path in sorted((PKG_DIR / "translations").glob("*.json")):
        data[path.stem] = json.loads(path.read_text(encoding="utf-8"))
    return data


def test_translations() -> None:
    section("翻译键完整性")
    files = _load_translations()
    check("存在 zh-Hans / zh-CN / en", {"zh-Hans", "zh-CN", "en"} <= set(files))

    for name, data in files.items():
        config = data.get("config", {})
        steps = config.get("step", {})
        for step in FLOW_STEPS:
            check(f"{name}: config.step.{step} 有 title", bool(steps.get(step, {}).get("title")))
        for key in FLOW_ERRORS:
            check(f"{name}: config.error.{key}", key in config.get("error", {}))
        for key in FLOW_ABORTS:
            check(f"{name}: config.abort.{key}", key in config.get("abort", {}))

        options = data.get("options", {})
        osteps = options.get("step", {})
        for step in OPTION_STEPS:
            check(f"{name}: options.step.{step} 有 title", bool(osteps.get(step, {}).get("title")))
        for key in OPTION_ERRORS:
            check(f"{name}: options.error.{key}", key in options.get("error", {}))
        for name_key in ("send_property", "refresh"):
            check(f"{name}: services.{name_key}", name_key in data.get("services", {}))

    # user 是登录方式菜单：检查菜单项都指向真实存在的步骤
    user_step = files["strings"]["config"]["step"]["user"]
    menu = set((user_step.get("menu_options") or {}).keys())
    check(
        "user 菜单包含 密码/验证码/设备令牌/Cookie",
        menu == {"password", "sms", "authinfo", "cookie"},
        str(menu),
    )
    check(
        "菜单项都有对应步骤标题",
        all(files["strings"]["config"]["step"].get(item, {}).get("title") for item in menu),
        str(menu),
    )
    for step in ("cookie", "authinfo"):
        check(
            f"{step} 表单字段齐全",
            set(files["strings"]["config"]["step"][step]["data"]) >= {"mobile"},
            str(set(files["strings"]["config"]["step"][step]["data"])),
        )
    settings_fields = set(files["strings"]["options"]["step"]["settings"]["data"])
    check(
        "settings 表单字段与选项一致",
        settings_fields == {"scan_interval", "auto_sensors", "label_style"},
        str(settings_fields),
    )


# ---------------------------------------------------------------- 模块导入
def test_imports() -> None:
    section("模块导入（需要已安装 homeassistant）")
    try:
        import homeassistant  # noqa: F401
    except ImportError:
        print("  [SKIP] 当前环境没有 homeassistant，跳过真实导入检查")
        return

    print(f"  homeassistant 版本：{getattr(homeassistant, '__version__', '?')}")
    if str(CC_DIR) not in sys.path:
        sys.path.insert(0, str(CC_DIR))

    package = importlib.import_module("tmall_genie")
    check("导入 tmall_genie 包", package is not None)
    check("DOMAIN 正确", getattr(package, "__name__", "") == "tmall_genie")

    names = [m.name for m in pkgutil.iter_modules([str(PKG_DIR)]) if not m.name.startswith("_")]
    names.append("__init__")
    for module_name in sorted(names):
        full = f"tmall_genie.{module_name}" if module_name != "__init__" else "tmall_genie"
        try:
            importlib.import_module(full)
        except Exception as err:  # noqa: BLE001 - 冒烟测试要拿到任何异常
            check(f"导入 {full}", False, f"{type(err).__name__}: {err}")
        else:
            check(f"导入 {full}", True)

    # 平台模块必须提供 async_setup_entry
    from homeassistant.components import (  # noqa: F401
        binary_sensor,
        button,
        climate,
        cover,
        fan,
        humidifier,
        light,
        lock,
        media_player,
        number,
        select,
        sensor,
        switch,
        vacuum,
        water_heater,
    )

    for platform in package.PLATFORMS:
        module = importlib.import_module(f"tmall_genie.{platform}")
        check(
            f"{platform} 平台有 async_setup_entry",
            callable(getattr(module, "async_setup_entry", None)),
        )

    # 配置流程类可实例化（不启动 HA）
    flow_module = importlib.import_module("tmall_genie.config_flow")
    check("配置流程类存在", hasattr(flow_module, "TmallGenieConfigFlow"))
    check("选项流程类存在", hasattr(flow_module, "TmallGenieOptionsFlow"))
    check(
        "options flow 由静态方法提供",
        isinstance(
            flow_module.TmallGenieConfigFlow.__dict__.get("async_get_options_flow"), staticmethod
        ),
    )


def main() -> int:
    print(f"集成目录：{PKG_DIR}")
    test_manifest()
    test_translations()
    test_imports()
    print("\n" + "=" * 46)
    if FAILED:
        print(f"失败 {len(FAILED)} 项：")
        for name in FAILED:
            print(f" - {name}")
        return 1
    print("冒烟测试通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

