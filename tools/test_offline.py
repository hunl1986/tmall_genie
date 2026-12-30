"""天猫精灵集成的离线自测（不依赖 Home Assistant / 不联网）.

用法::

    python tools/test_offline.py

覆盖：mtop 签名、密码 RSA 加密、Cookie 解析、设备对象归一化、
在线判定、属性合并、设备显示名、品类档案匹配与实体生成。
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import importlib
import json
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG_DIR = ROOT / "custom_components" / "tmall_genie"

# 让 ``tmall_genie.xxx`` 可以按包方式导入，但不执行 __init__.py（它依赖 HA）
pkg = types.ModuleType("tmall_genie")
pkg.__path__ = [str(PKG_DIR)]
sys.modules.setdefault("tmall_genie", pkg)

const = importlib.import_module("tmall_genie.const")
api = importlib.import_module("tmall_genie.api")
profiles = importlib.import_module("tmall_genie.profiles")

FAILED: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  [OK] {name}")
    else:
        FAILED.append(name)
        print(f"  [FAIL] {name} {detail}")


def section(title: str) -> None:
    print(f"\n== {title} ==")


# ---------------------------------------------------------------- 签名 / 加密
def test_sign() -> None:
    section("mtop 签名")
    token, ts, appkey, data = "abc123", "1735000000000", const.APPKEY, '{"a":1}'
    expect = hashlib.md5(f"{token}&{ts}&{appkey}&{data}".encode()).hexdigest()
    got = api.mtop_sign(token, ts, appkey, data)
    check("sign = md5(token&t&appKey&data)", got == expect)
    check("sign 是 32 位小写十六进制", len(got) == 32 and got == got.lower())

    check("utdid 长度 24", len(api.gen_utdid()) == 24)
    check("utdid 可用种子复现", api.gen_utdid("seed") == api.gen_utdid("seed"))


def test_rsa() -> None:
    section("密码 RSA 加密")
    n, e = api._rsa_public_numbers(const.LOGIN_RSA_PUBKEY)
    check("公钥模长 1024 位", n.bit_length() == 1024, f"实际 {n.bit_length()}")
    check("公钥指数 65537", e == 65537)

    padded = api._pkcs1_pad(b"password123", 128)
    check("PKCS#1 头部 00 02", padded[:2] == b"\x00\x02")
    check("PKCS#1 长度 128", len(padded) == 128)
    body = padded[2:-len(b"password123") - 1]
    check("填充段无 0x00", b"\x00" not in body)
    check("分隔符 + 明文完整", padded.endswith(b"\x00password123"))

    cipher = api.rsa_encrypt_password("password123")
    raw = base64.b64decode(cipher)
    check("密文 128 字节 Base64", len(raw) == 128)

    # 用自建密钥对做一次完整闭环：SPKI 解析 → PKCS#1 填充 → 加密 → 私钥解密
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import padding as _pad
        from cryptography.hazmat.primitives.asymmetric import rsa as _rsa
    except ImportError:
        print("  [SKIP] 未安装 cryptography，跳过 RSA 闭环验证")
    else:
        key = _rsa.generate_private_key(public_exponent=65537, key_size=1024)
        spki = key.public_key().public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        original = api.LOGIN_RSA_PUBKEY
        api.LOGIN_RSA_PUBKEY = base64.b64encode(spki).decode()
        try:
            local_cipher = api.rsa_encrypt_password("P@ssw0rd 中文")
            decrypted = key.decrypt(base64.b64decode(local_cipher), _pad.PKCS1v15())
            check("RSA 闭环：私钥可解出原密码", decrypted.decode() == "P@ssw0rd 中文")
            first = api.rsa_encrypt_password("same")
            second = api.rsa_encrypt_password("same")
            check("每次加密填充随机（密文不同）", first != second)
        finally:
            api.LOGIN_RSA_PUBKEY = original

    too_long = "x" * 200
    try:
        api.rsa_encrypt_password(too_long)
    except api.TmallGenieError:
        check("超长密码抛出异常", True)
    else:
        check("超长密码抛出异常", False)


def test_cookie() -> None:
    section("Cookie 解析")
    raw = "cookie2=abc==; _m_h5_tk=tok123_1735000000000; unb=2200; x=1"
    cookies = api.parse_cookie_string(raw)
    check("解析出 4 项", len(cookies) == 4, str(cookies))
    check("值里的等号保留", cookies["cookie2"] == "abc==")
    check("换行也能拆分", len(api.parse_cookie_string("a=1\nb=2")) == 2)
    check("还原成 Cookie 头", api.cookie_to_string({"a": "1", "b": "2"}) == "a=1; b=2")


def test_device_fingerprint() -> None:
    section("设备指纹（v1.4.2 回滚：不跟浏览器 cna 走）")
    own = "A" + "1" * 23
    check("自产指纹格式被认可", api.is_own_utdid(own))
    check("浏览器 cna 不算自产指纹", not api.is_own_utdid("XsW2I7gkGiwBASQJilXD3a21"))

    client = api.MtopClient(None, cookies={"cookie2": "c", "_m_h5_tk": "tk_1"}, utdid=own)
    check("utdid 保持原值", client.utdid == own, client.utdid)
    check("不再提供并入浏览器 Cookie 的能力（v1.3.2）", not hasattr(client, "update_cookies"))
    check("也不再提供 x5sec 判定", not hasattr(client, "has_verify_pass"))
    check(
        "自己这轮拿到的 x5sec 仍可随会话带进请求",
        api.MtopClient(None, cookies={"x5sec": "abc"}, utdid=own).cookies.get("x5sec") == "abc",
    )

    polluted = "XsW2I7gkGiwBASQJilXD3a21"
    fixed = api.MtopClient(None, cookies={"cna": polluted}, utdid=polluted)
    check("历史污染指纹被纠正成自产格式", api.is_own_utdid(fixed.utdid), fixed.utdid)
    check(
        "纠正结果稳定（同一入参同一结果）",
        api.MtopClient(None, utdid=polluted).utdid == fixed.utdid,
    )
    check("构造时也丢掉 cookies 里的 cna", "cna" not in fixed.cookies, str(fixed.cookies))


def test_auth_info_import() -> None:
    section("authInfo 导入")
    client = api.MtopClient(None, cookies={}, utdid="A" + "0" * 23)

    model = {"accessToken": "at", "refreshToken": "rt", "userId": "u1", "expireTime": 123}
    check("直接给 model", client.set_auth_info(model) == model)
    check("userId 回填", client.user_id == "u1")

    client2 = api.MtopClient(None, cookies={}, utdid="A" + "0" * 23)
    whole = {"ret": ["SUCCESS::调用成功"], "data": {"model": {"accessToken": "at2"}}}
    check("整段响应自动取 model", client2.set_auth_info(whole)["accessToken"] == "at2")

    client3 = api.MtopClient(None, cookies={}, utdid="A" + "0" * 23)
    text = '{"data":{"model":{"accessToken":"at3"}}}'
    check("JSON 字符串自动取 model", client3.set_auth_info(text)["accessToken"] == "at3")

    client4 = api.MtopClient(None, cookies={}, utdid="A" + "0" * 23)
    prefixed = 'data=%7B%22accessToken%22%3A%22at4%22%7D'
    check("data= 前缀 + URL 编码", client4.set_auth_info(prefixed)["accessToken"] == "at4")

    for bad, label in (
        ("", "空字符串"),
        ("not json", "非 JSON"),
        ("{}", "空对象"),
        ('{"foo":1}', "没有令牌字段"),
        ([], "数组"),
    ):
        try:
            api.MtopClient(None, cookies={}, utdid="A" + "0" * 23).set_auth_info(bad)
        except api.AuthError:
            check(f"拒绝非法输入：{label}", True)
        else:
            check(f"拒绝非法输入：{label}", False, str(bad))

    # 已经给过 authInfo 时 get_auth_info 不再请求网关
    client5 = api.MtopClient(None, cookies={}, utdid="A" + "0" * 23)
    client5.auth_info = model
    got = asyncio.run(client5.get_auth_info())
    check("authInfo 命中缓存不联网", got == model)


# ---------------------------------------------------------------- 设备解析
RAW_DEVICE = {
    "devId": "tg_0001",
    "uuid": "uuid-0001",
    "alias": "客厅灯",
    "devName": "智能球泡灯",
    "devType": "灯",
    "devTypeEn": "lightbulb",
    "productKey": "pk_light_01",
    "model": "TGL-01",
    "brand": "天猫精灵",
    "icon": "http://x/light.png",
    "skillId": 1024,
    "mac": "aa:bb:cc:dd:ee:ff",
    "onlineState": "1",
    "platform": {"name": "AliGenie"},
    "properties": {"powerstate": "on", "brightness": 80, "junk": {"a": 1}},
}


def test_device() -> None:
    section("设备对象归一化")
    device = api.normalize_device(RAW_DEVICE)
    check("dev_id 取 devId", device["dev_id"] == "tg_0001")
    check("别名保留中文", device["alias"] == "客厅灯")
    check("型号取 devName", device["dev_name"] == "智能球泡灯")
    check("devTypeEn 小写安全", device["dev_type_en"] == "lightbulb")
    check("platform 取 name", device["platform"] == "AliGenie")
    check("skillId 原样保留（数字）", device["skill_id"] == 1024)
    check("在线状态解析", device["online"] is True)
    check("属性扁平化", device["properties"]["brightness"] == 80)

    check("as_bool 认识 on/1/true", all(api.as_bool(v) for v in ("on", 1, "true", "online")))
    check("as_bool 认识 off/0", api.as_bool("0") is False and api.as_bool("off") is False)
    check("as_bool 未知返回 None", api.as_bool("whatever") is None)

    check(
        "离线设备判定（onlineState=0）",
        api.is_online({"onlineState": "0"}) is False,
    )
    check(
        "状态里带 deviceStatus 优先",
        api.is_online({}, {"deviceStatus": {"status": "offline"}}) is False,
    )
    check("无在线字段默认在线", api.is_online({}) is True)

    merged = api.collect_properties(
        {"properties": '{"powerstate":"on","mode":"reading"}'},
        {"data": {"brightness": 30}},
        {"temperature": 26},
    )
    check("字符串属性被解析", merged.get("powerstate") == "on")
    check("多来源合并", merged.get("brightness") == 30 and merged.get("temperature") == 26)
    check("deviceStatus 的 desc 不当作属性", "desc" not in merged)
    check("deviceStatus 对象整体跳过", api.collect_properties({"deviceStatus": {"desc": "在线", "icon": "x"}}) == {})


def test_label() -> None:
    section("设备显示名（别名（型号））")
    device = api.normalize_device(RAW_DEVICE)
    check("默认 alias_model", api.device_label(device) == "客厅灯（智能球泡灯）")
    check("alias 风格", api.device_label(device, "alias") == "客厅灯")
    check("model 风格", api.device_label(device, "model") == "智能球泡灯")
    only_alias = {"alias": "卧室灯", "dev_id": "x"}
    check("缺型号时退化为别名", api.device_label(only_alias) == "卧室灯")
    only_model = {"dev_name": "插座", "dev_id": "y"}
    check("缺别名时退化为型号", api.device_label(only_model) == "插座")
    check("全缺时用 dev_id", api.device_label({"dev_id": "z"}) == "z")


# ---------------------------------------------------------------- 品类档案
def test_profiles() -> None:
    section("品类档案")
    loaded = profiles.load_profiles()
    check("内置档案数量 >= 16", len(loaded) >= 16, f"实际 {len(loaded)}")
    ids = {p.id for p in loaded}
    expect_ids = {
        "light",
        "switch",
        "climate",
        "cover",
        "fan",
        "humidifier",
        "vacuum",
        "lock",
        "media_player",
        "water_heater",
        "sensor_climate",
        "sensor_motion",
        "sensor_contact",
        "sensor_smoke",
        "sensor_water",
        "generic",
    }
    check("关键品类齐全", expect_ids <= ids, str(expect_ids - ids))

    cases = {
        "lightbulb": "light",
        "light": "light",
        "switch": "switch",
        "aircondition": "climate",
        "curtain": "cover",
        "fan": "fan",
        "airpurifier": "fan",
        "humidifier": "humidifier",
        "robotcleaner": "vacuum",
        "smartlock": "lock",
        "speaker": "media_player",
        "waterheater": "water_heater",
    }
    for dev_type_en, expect in cases.items():
        device = {"dev_type_en": dev_type_en, "dev_type": "", "alias": "", "dev_name": ""}
        profile = profiles.match_profile(device, loaded)
        got = profile.id if profile else None
        check(f"devTypeEn={dev_type_en} → {expect}", got == expect, f"实际 {got}")

    unknown = {"dev_type_en": "unknownthing", "dev_type": "神秘设备", "alias": "x"}
    profile = profiles.match_profile(unknown, loaded)
    check("未知品类不误匹配非通用档案", profile is None or profile.id in ("generic",), str(profile))

    device = api.normalize_device(RAW_DEVICE)
    specs = profiles.build_specs(device, loaded)
    platforms = [s.platform for s in specs]
    import platform as _py_platform  # noqa: F401

    check("灯生成 light 实体", "light" in platforms, str(platforms))
    check("灯的主实体为 primary", any(s.primary for s in specs if s.platform == "light"))
    check(
        "档案覆盖的属性不再重复生成传感器",
        not any(s.platform == "sensor" and s.get("property") == "brightness" for s in specs),
    )
    check(
        "未覆盖属性自动补传感器",
        any(s.platform == "sensor" and s.get("property") == "junk" for s in specs) is False,
    )
    # junk 是 dict，本来就应该跳过
    extra_device = dict(device)
    extra_device["properties"] = dict(device["properties"], pm25=35)
    specs2 = profiles.build_specs(extra_device, loaded, extra_properties=["filterLife"])
    sensor_props = {s.get("property") for s in specs2 if s.platform == "sensor"}
    check("pm25 生成传感器", "pm25" in sensor_props, str(sensor_props))
    check("档案额外属性生成传感器", "filterLife" in sensor_props, str(sensor_props))

    for spec in specs2:
        check_once = spec.platform in profiles.SUPPORTED_PLATFORMS
        if not check_once:
            check(f"平台 {spec.platform} 受支持", False)
            break
    else:
        check("生成的实体平台均受支持", True)

    check(
        "unique_id 后缀唯一",
        len({s.uid_suffix for s in specs2}) == len(specs2),
    )

    # 自定义档案覆盖内置
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        custom = Path(tmp)
        (custom / "light.json").write_text(
            json.dumps(
                {
                    "id": "light",
                    "name": "自定义灯",
                    "priority": 50,
                    "match": {"dev_type_en": ["lightbulb"]},
                    "entities": [
                        {"platform": "switch", "key": "main", "property": "powerstate"}
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        merged = profiles.load_profiles(custom)
        light = next(p for p in merged if p.id == "light")
        check("自定义档案覆盖同名内置", light.source == "custom", light.source)
        check("自定义档案生效", light.entities[0]["platform"] == "switch")


def test_all_profiles_shape() -> None:
    section("档案格式自检")
    loaded = profiles.load_profiles()
    for profile in loaded:
        ok = bool(profile.entities) and all(
            isinstance(e, dict) and e.get("platform") in profiles.SUPPORTED_PLATFORMS
            for e in profile.entities
        )
        check(f"档案 {profile.id} 的实体平台合法", ok)
        matched = bool(
            profile.match_dev_type_en
            or profile.match_dev_type
            or profile.match_product_key
            or profile.match_keywords
        ) or profile.id == "generic"
        check(f"档案 {profile.id} 有匹配条件", matched)


def test_verify_url() -> None:
    section("风控验证地址")
    raw = (
        "https://h5api.m.taobao.com:443//h5/mtop.taobao.mloginService.smsSend/1.0/"
        "_____tmd_____/punish?x5step=2&action=captcha&pureCaptcha=true"
    )
    url = api.clean_verify_url(raw)
    check("去掉默认端口 :443", ":443" not in url, url)
    check("路径里的双斜杠被收成一条", "com//" not in url and "/h5/mtop" in url, url)
    check("查询串原样保留", "action=captcha" in url and "x5step=2" in url, url)
    check("None 不炸", api.clean_verify_url(None) is None)
    check(
        "异常时（风控地址被清洗过）也可直接点开",
        api.clean_verify_url("http://a.com:80/x//y") == "http://a.com/x/y",
        api.clean_verify_url("http://a.com:80/x//y"),
    )


def main() -> int:
    print(f"集成目录：{PKG_DIR}")
    test_sign()
    test_rsa()
    test_cookie()
    test_verify_url()
    test_device_fingerprint()
    test_auth_info_import()
    test_device()
    test_label()
    test_profiles()
    test_all_profiles_shape()

    print("\n" + "=" * 46)
    if FAILED:
        print(f"失败 {len(FAILED)} 项：")
        for name in FAILED:
            print(f" - {name}")
        return 1
    print("全部离线自测通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


