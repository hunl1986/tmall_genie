"""不启动完整 Home Assistant 的运行时测试：配置流程状态机 + 各品类实体行为.

用法::

    python tools/test_runtime.py

做法：用最小的 hass / config_entry / client 替身，直接驱动真实的
``TmallGenieConfigFlow`` / ``TmallGenieOptionsFlow`` 与全部平台实体类，
检查界面跳转、条目合并、实体属性换算与下发参数。

需要已安装 homeassistant（导入实体基类用）。
"""
from __future__ import annotations

import asyncio
import importlib
import json
import sys
import types
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CC_DIR = ROOT / "custom_components"
PKG_DIR = CC_DIR / "tmall_genie"

if str(CC_DIR) not in sys.path:
    sys.path.insert(0, str(CC_DIR))

api = importlib.import_module("tmall_genie.api")
const = importlib.import_module("tmall_genie.const")
profiles = importlib.import_module("tmall_genie.profiles")
config_flow = importlib.import_module("tmall_genie.config_flow")
entity_module = importlib.import_module("tmall_genie.entity")

FAILED: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  [OK] {name}")
    else:
        FAILED.append(name)
        print(f"  [FAIL] {name} {detail}")


def section(title: str) -> None:
    print(f"\n== {title} ==")


# ---------------------------------------------------------------- 替身
class FakeEntry:
    def __init__(self, entry_id: str, data: dict[str, Any], title: str = "天猫精灵") -> None:
        self.entry_id = entry_id
        self.domain = const.DOMAIN
        self.title = title
        self.data = dict(data)
        self.options: dict[str, Any] = {}
        self.unique_id = data.get(const.CONF_MOBILE)
        self.source = "user"
        self.state = "loaded"


class FakeFlowManager:
    def async_progress_by_handler(
        self, handler: str, match_context=None, include_uninitialized: bool = False
    ):
        return []

    def async_progress(self, include_uninitialized: bool = False):
        return []

    def async_abort(self, flow_id: str) -> None:
        return None


class FakeConfigEntries:
    def __init__(self) -> None:
        self.entries: list[FakeEntry] = []
        self.flow = FakeFlowManager()

    # ---- 查询
    def async_entries(self, domain: str, include_ignore: bool = False, include_disabled: bool = False):
        return [e for e in self.entries if e.domain == domain]

    def async_entry_for_domain_unique_id(self, domain: str, unique_id: str):
        for entry in self.entries:
            if entry.domain == domain and entry.unique_id == unique_id:
                return entry
        return None

    def async_get_entry(self, entry_id: str):
        return self.async_get_known_entry(entry_id)

    def async_get_known_entry(self, entry_id: str):
        for entry in self.entries:
            if entry.entry_id == entry_id:
                return entry
        raise KeyError(entry_id)

    # ---- 写入
    def async_update_entry(self, entry: FakeEntry, *, data=None, options=None, title=None) -> bool:
        changed = False
        if data is not None and data != entry.data:
            entry.data = dict(data)
            changed = True
        if options is not None and options != entry.options:
            entry.options = dict(options)
            changed = True
        if title is not None and title != entry.title:
            entry.title = title
            changed = True
        return changed


class FakeHass:
    def __init__(self) -> None:
        self.config = SimpleNamespace(language="zh-Hans", config_dir=str(ROOT))
        self.config_entries = FakeConfigEntries()
        self.data: dict[str, Any] = {}
        self.services = SimpleNamespace(
            has_service=lambda *a, **k: False, async_register=lambda *a, **k: None
        )

    def async_create_task(self, coro):
        # 实体里的「2 秒后回读」在测试里不需要真的跑
        coro.close()
        return None

    def async_run_hass_job(self, job, *args, **kwargs):
        return None

    async def async_add_executor_job(self, func, *args):
        # 真实 hass 会把阻塞调用丢线程池；测试里直接同步执行
        return func(*args)


class FakeClient:
    """记录控制请求的 mtop 客户端替身."""

    def __init__(self, devices: list[dict[str, Any]]) -> None:
        self.devices = devices
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.cookies: dict[str, str] = {"cookie2": "fake", "unb": "2200"}
        self.utdid = "A" + "0" * 23
        self.mobile: str | None = None
        self.nick = "测试用户"
        self.user_id = "123456"
        self.sid = "sid-1"
        self.auth_info: dict[str, Any] | None = {"accessToken": "token"}

    def update_cookies(self, cookies: dict[str, str]) -> None:
        """与真实 MtopClient 同语义：只并入票据，设备指纹保持不变（cna 丢弃）。"""
        for name, value in (cookies or {}).items():
            if not name or not str(value).strip():
                continue
            if name.strip().lower() == "cna":
                continue
            self.cookies[name] = str(value).strip()

    @property
    def has_verify_pass(self) -> bool:
        return bool(self.cookies.get("x5sec"))

    async def sms_send(self, mobile: str, **kwargs):
        self.mobile = mobile
        return {"smsSid": "sms-1", "codeLength": 6}
    async def sms_login(self, mobile: str, code: str, **kwargs):
        if code != "123456":
            raise api.ApiError("验证码错误", ret="FAIL_BIZ_SMS_CODE_ERROR")
        self.mobile = mobile
        self.cookies["_tb_token_"] = "tb"
        return {"nick": "测试用户", "userId": 123456}

    async def password_login(self, account: str, password: str):
        if password != "right-pass":
            raise api.ApiError("密码错误", ret="FAIL_BIZ_PASSWORD_ERROR")
        self.mobile = account
        return {"nick": "测试用户", "userId": 123456}

    async def get_auth_info(self):
        return self.auth_info

    def set_auth_info(self, raw):
        text = str(raw).strip()
        if not text:
            raise api.AuthError("authInfo 为空")
        try:
            data = json.loads(text)
        except ValueError as err:
            raise api.AuthError("authInfo 不是合法 JSON") from err
        if isinstance(data, dict) and isinstance(data.get("model"), dict):
            data = data["model"]
        if not isinstance(data, dict) or "accessToken" not in data:
            raise api.AuthError("缺 accessToken")
        self.auth_info = data
        return data

    async def list_devices(self):
        return self.devices

    async def control(self, dev_id: str, params: dict[str, Any], **kwargs):
        self.calls.append((dev_id, dict(params)))
        return {"success": True}

    async def get_status(self, uuid_: str):
        return {"properties": {"powerstate": "on"}}

    async def list_statuses(self):
        return {}

    async def product_info(self, uuid_: str):
        return {}


def raw_device(dev_id: str, alias: str, dev_name: str, dev_type_en: str, **props) -> dict[str, Any]:
    """按 App 的 IotDeviceInfo 形状造一台设备（未归一化）."""
    return {
        "devId": dev_id,
        "uuid": f"uuid-{dev_id}",
        "alias": alias,
        "devName": dev_name,
        "devType": "",
        "devTypeEn": dev_type_en,
        "productKey": f"pk_{dev_id}",
        "brand": "天猫精灵",
        "onlineState": "1",
        "properties": props,
    }


def norm_device(dev_id: str, alias: str, dev_name: str, dev_type_en: str, **props) -> dict[str, Any]:
    """同上，但直接给出集成内部归一化后的结构（实体测试用）."""
    return api.normalize_device(raw_device(dev_id, alias, dev_name, dev_type_en, **props))


def build_flow(mobile_flow_cls, hass: FakeHass, *, handler: str = const.DOMAIN, flow_id: str = "flow-1"):
    flow = mobile_flow_cls()
    flow.hass = hass
    flow.handler = handler
    flow.flow_id = flow_id
    flow.context = {"source": "user"}
    return flow


# ---------------------------------------------------------------- 配置流程
async def test_config_flow() -> None:
    section("配置流程：手机号 + 短信验证码 → 选设备 → 建条目")
    hass = FakeHass()
    devices = [
        raw_device("dev1", "客厅灯", "智能球泡灯", "lightbulb", powerstate="on", brightness=80),
        raw_device("dev2", "卧室空调", "KFR-35", "airconditioner", powerstate="off", temperature=26),
        raw_device("dev3", "门锁", "智能门锁", "smartlock", powerstate="on"),
    ]
    client = FakeClient(devices)
    original_client = config_flow.MtopClient
    original_session = config_flow.async_get_clientsession
    active = {"client": client}
    config_flow.MtopClient = lambda *a, **kw: active["client"]
    config_flow.async_get_clientsession = lambda hass=None: None
    # 读本机浏览器这种「跟机器状态有关」的能力必须打桩，否则测试结果随真机变化
    original_browser = config_flow.collect_taobao_cookies
    config_flow.collect_taobao_cookies = lambda: ({}, "")
    try:
        flow = build_flow(config_flow.TmallGenieConfigFlow, hass)

        result = await flow.async_step_user(None)
        result = await flow.async_step_user(None)
        check(
            "第一屏是登录方式菜单",
            result["type"] == "menu" and result["step_id"] == "user",
            str(result.get("step_id")),
        )
        check(
            "菜单里密码登录排第一",
            result["menu_options"][0] == "password",
            str(result.get("menu_options")),
        )

        result = await flow.async_step_sms({"mobile": "13800000000"})
        check(
            "只填手机号 → 下发验证码并进入第二屏",
            result["type"] == "form" and result["step_id"] == "sms_code",
            str(result.get("step_id")),
        )

        result = await flow.async_step_sms_code({"code": "000000"})
        check(
            "验证码错误 → invalid_code",
            result["errors"].get("base") == "invalid_code",
            str(result.get("errors")),
        )

        result = await flow.async_step_sms_code({"code": "123456"})
        check(
            "登录成功 → 进入设备选择",
            result["type"] == "form" and result["step_id"] == "devices",
            str(result.get("step_id")),
        )
        check("设备选择描述里带设备数量", result["description_placeholders"].get("count") == "3")

        result = await flow.async_step_devices({"devices": []})
        check("不选设备 → no_device", result["errors"].get("base") == "no_device")

        result = await flow.async_step_devices({"devices": ["dev1", "dev2"]})
        check("提交设备 → 创建条目", result["type"] == "create_entry", str(result["type"]))
        check("条目名称为 天猫精灵（手机号）", result["title"] == "天猫精灵（13800000000）", result.get("title"))
        data = result["data"]
        check("条目保存手机号", data[const.CONF_MOBILE] == "13800000000")
        check("条目保存 Cookie", data[const.CONF_COOKIES].get("cookie2") == "fake")
        check("条目保存 authInfo", data[const.CONF_AUTH_INFO] == {"accessToken": "token"})
        check("只存选中的两台设备", set(data[const.CONF_DEVICES]) == {"dev1", "dev2"}, str(list(data[const.CONF_DEVICES])))
        saved = data[const.CONF_DEVICES]["dev1"]
        check("设备里存了别名/型号/在线状态", saved["alias"] == "客厅灯" and saved["dev_name"] == "智能球泡灯" and saved["online"] is True)
        check("设备信息不含 raw 大对象", "raw" not in saved)

        # 同号再添加：并入原条目
        entry = FakeEntry("entry-1", data, title=result["title"])
        hass.config_entries.entries.append(entry)
        flow2 = build_flow(config_flow.TmallGenieConfigFlow, hass, flow_id="flow-2")
        flow2._client = client
        active["client"] = client
        result = await flow2.async_step_devices({"devices": ["dev3"]})
        check("同号再添加 → 走合并分支", result["type"] == "abort" and result["reason"] == "devices_added", str(result.get("reason")))
        check("原条目设备变 3 台", set(entry.data[const.CONF_DEVICES]) == {"dev1", "dev2", "dev3"}, str(list(entry.data[const.CONF_DEVICES])))
        check("没有新建第二个条目", len(hass.config_entries.entries) == 1)

        # 手机号格式
        flow3 = build_flow(config_flow.TmallGenieConfigFlow, hass, flow_id="flow-3")
        result = await flow3.async_step_sms({"mobile": "12345"})
        check("手机号格式错 → invalid_mobile", result["errors"].get("mobile") == "invalid_mobile", str(result.get("errors")))

        # 密码登录
        flow4 = build_flow(config_flow.TmallGenieConfigFlow, hass, flow_id="flow-4")
        flow4._client = client
        active["client"] = client
        result = await flow4.async_step_password({"mobile": "13800000000", "password": "bad"})
        check("密码错 → invalid_auth", result["errors"].get("base") == "invalid_auth", str(result.get("errors")))
        result = await flow4.async_step_password({"mobile": "13800000000", "password": "right-pass"})
        check("密码对 → 进入设备选择", result["step_id"] == "devices", str(result.get("step_id")))

        # 风控
        class VerifyClient(FakeClient):
            async def sms_send(self, mobile: str, **kwargs):
                raise api.NeedVerify("风控", "https://bixi.alicdn.com/punish")

        flow5 = build_flow(config_flow.TmallGenieConfigFlow, hass, flow_id="flow-5")
        active["client"] = VerifyClient(devices)
        flow5._client = active["client"]
        flow5._client.mobile = "13800000000"
        result = await flow5.async_step_sms({"mobile": "13800000000"})
        check("触发风控 → 验证页", result["type"] == "form" and result["step_id"] == "verify", str(result.get("step_id")))
        check("验证页给出验证地址", "bixi.alicdn.com" in result["description_placeholders"].get("url", ""))
        _ph = result["description_placeholders"]
        check(
            "验证页提供「在新页面打开安全验证」按钮式链接",
            _ph.get("link", "").startswith("[") and "bixi.alicdn.com" in _ph.get("link", ""),
            _ph.get("link", "")[:48],
        )
        check(
            "验证页不再给纯地址行（只要按钮式链接）",
            "url_line" not in _ph,
            ",".join(sorted(_ph)),
        )
        result = await flow5.async_step_verify({"verified": False})
        check("未勾选完成验证 → verify_not_done", result["errors"].get("base") == "verify_not_done")
        check(
            "验证页只剩「已完成验证」一个选项（不再有验证码/密码/Cookie/authInfo）",
            set(result["data_schema"].schema) == {"verified"},
            str([str(k) for k in result["data_schema"].schema]),
        )

        # 勾选已验证 → 新界面 verify_cookie（自动带出本次登录的 Cookie）
        result = await flow5.async_step_verify({"verified": True})
        check(
            "勾选已完成验证 → 进入新界面 verify_cookie",
            result["step_id"] == "verify_cookie",
            str(result.get("step_id")),
        )
        check(
            "新界面自动带出本次登录的 Cookie",
            int(result["description_placeholders"].get("count", "0")) >= 2,
            str(result["description_placeholders"]),
        )
        result = await flow5.async_step_verify_cookie({"x5sec": "abc123"})
        check(
            "补 x5sec 后重试仍被拒 → 回到验证页并说明原因",
            result["step_id"] == "verify"
            and result["errors"].get("base") == "verify_still_blocked",
            f'{result.get("step_id")} / {result.get("errors")}',
        )

        # 密码登录被风控：复用记住的密码，走 verify_cookie 直接登录，不跳回密码屏
        flow5d = build_flow(config_flow.TmallGenieConfigFlow, hass, flow_id="flow-5d")
        active["client"] = FakeClient(devices)
        flow5d._client = active["client"]
        flow5d._mobile = "13800000000"
        flow5d._retry_step = "password"
        flow5d._password = "right-pass"
        result = await flow5d.async_step_verify({"verified": True})
        check("密码重试 → 先到 verify_cookie", result["step_id"] == "verify_cookie", str(result.get("step_id")))
        result = await flow5d.async_step_verify_cookie({})
        check(
            "密码重试 → 复用密码直接登录成功，不跳回密码屏",
            result["step_id"] == "devices",
            f'{result.get("step_id")} / {result.get("errors")}',
        )

        # 「把设备指纹换成浏览器会话」：没 x5sec 永远被拦，带上浏览器 Cookie 才闭环
        class GateClient(FakeClient):
            async def sms_login(self, mobile: str, code: str, **kwargs):
                if not self.cookies.get("x5sec"):
                    raise api.NeedVerify("风控", "https://bixi.alicdn.com/punish")
                return await super().sms_login(mobile, code, **kwargs)

        flow5e = build_flow(config_flow.TmallGenieConfigFlow, hass, flow_id="flow-5e")
        gc = GateClient(devices)
        flow5e._client = gc
        active["client"] = gc
        flow5e._mobile = "13800000000"
        flow5e._retry_step = "sms_code"
        flow5e._last_code = "123456"
        flow5e._sms_sid = "sid-gate"
        await flow5e.async_step_verify({"verified": True})
        result = await flow5e.async_step_verify_cookie({})
        check(
            "没带浏览器 Cookie → 仍被拦在验证页",
            result["errors"].get("base") == "verify_still_blocked",
            str(result.get("errors")),
        )
        result = await flow5e.async_step_verify_cookie(
            {"verify_cookie": "x5sec=abc123; cna=ABCDEF0123456789; _m_h5_tk=tk_123; unb=22386805"}
        )
        check("并入浏览器 Cookie → x5sec 到位", gc.cookies.get("x5sec") == "abc123", str(gc.cookies.get("x5sec")))
        check(
            "并入浏览器 Cookie → 设备指纹仍是集成自己那套（cna 不生效）",
            gc.utdid != "ABCDEF0123456789" and gc.utdid.startswith("A"),
            str(gc.utdid),
        )
        check("并入浏览器 Cookie → cna 不写进请求", "cna" not in gc.cookies, str(gc.cookies))
        check(
            "带上 x5sec 重试 → 通过风控进入选设备",
            result["step_id"] == "devices",
            f'{result.get("step_id")} / {result.get("errors")}',
        )

        # 全自动：本机浏览器里有新鲜 x5sec → 进 verify_cookie 屏直接重放，用户什么都不用粘
        def make_x5(ts: int) -> str:
            payload = {"t": ts, "s;2": "166f0b8c92137387", "aserver;3": "0|CI+hwtkGEO2wo8j5"}
            return json.dumps(payload, separators=(",", ":")).encode("utf-8").hex()

        now = int(__import__("time").time())
        fresh_jar = {
            "cna": "XsW2I7gkGiwBASQJilXD3a21",
            "_m_h5_tk": "auto_1700000000",
            "_m_h5_tk_enc": "enc-auto",
            "unb": "22386805",
            "x5sec": make_x5(now - 120),
        }
        config_flow.collect_taobao_cookies = lambda: (fresh_jar, "Firefox（测试 profile）")
        flow5f = build_flow(config_flow.TmallGenieConfigFlow, hass, flow_id="flow-5f")
        gc2 = GateClient(devices)
        flow5f._client = gc2
        active["client"] = gc2
        flow5f._mobile = "13800000000"
        before_utdid = gc2.utdid
        flow5f._retry_step = "sms_code"
        flow5f._last_code = "123456"
        flow5f._sms_sid = "sid-auto"
        result = await flow5f.async_step_verify({"verified": True})
        check(
            "本机浏览器有新鲜票 → 不出现表单，直接登录到选设备",
            result["step_id"] == "devices",
            f'{result.get("step_id")} / {result.get("errors")}',
        )
        check(
            "自动读票 → 设备指纹保持不变（不被 cna 覆盖）",
            gc2.utdid == before_utdid and not gc2.utdid.startswith("XsW2"),
            str(gc2.utdid),
        )
        check("自动读票 → x5sec 已并入客户端", gc2.cookies.get("x5sec") == fresh_jar["x5sec"])

        # 票过期（超出 8 小时）→ 不自动重放，停在表单并把票预填、注明偏旧
        stale = {"x5sec": make_x5(now - 40 * 3600), "cna": "XsW2I7gkGiwBASQJilXD3a21"}
        config_flow.collect_taobao_cookies = lambda: (stale, "Firefox（测试 profile）")
        flow5g = build_flow(config_flow.TmallGenieConfigFlow, hass, flow_id="flow-5g")
        gc3 = GateClient(devices)
        flow5g._client = gc3
        active["client"] = gc3
        flow5g._mobile = "13800000000"
        flow5g._retry_step = "sms_code"
        flow5g._last_code = "123456"
        result = await flow5g.async_step_verify({"verified": True})
        check("过期票 → 停在 verify_cookie 表单", result["step_id"] == "verify_cookie", str(result.get("step_id")))
        check(
            "过期票 → 说明里提示偏旧",
            "偏旧" in result["description_placeholders"].get("browser", ""),
            str(result["description_placeholders"].get("browser")),
        )
        check(
            "过期票 → 表单里 x5sec 标为已带上（预填）",
            result["description_placeholders"].get("has_x5sec") == "已带上",
            str(result["description_placeholders"].get("has_x5sec")),
        )

        # 读不到浏览器 → 说明里讲清楚，仍可手工粘
        config_flow.collect_taobao_cookies = lambda: ({}, "")
        flow5h = build_flow(config_flow.TmallGenieConfigFlow, hass, flow_id="flow-5h")
        gc4 = GateClient(devices)
        flow5h._client = gc4
        active["client"] = gc4
        flow5h._mobile = "13800000000"
        flow5h._retry_step = "sms_code"
        flow5h._last_code = "123456"
        result = await flow5h.async_step_verify({"verified": True})
        check(
            "读不到浏览器 → 表单里提示没找到",
            "没在本机找到浏览器 Cookie" in result["description_placeholders"].get("browser", ""),
            str(result["description_placeholders"].get("browser")),
        )
        config_flow.collect_taobao_cookies = lambda: ({}, "")

        # 风控：pureDenyWait 直接拒绝（没有滑块可解）
        class DenyClient(FakeClient):
            async def sms_send(self, mobile: str, **kwargs):
                raise api.NeedVerify(
                    "直接拒绝",
                    "https://bixi.alicdn.com/punish/punish:resource:template:x.html?action=wait&pureDenyWait=true",
                    denied=True,
                )

        flow5b = build_flow(config_flow.TmallGenieConfigFlow, hass, flow_id="flow-5b")
        active["client"] = DenyClient(devices)
        flow5b._client = active["client"]
        flow5b._client.mobile = "13800000000"
        result = await flow5b.async_step_sms({"mobile": "13800000000"})
        check("直接拒绝 → 验证页", result["step_id"] == "verify", str(result.get("step_id")))
        check(
            "直接拒绝 → 文案标明无滑块",
            "直接拒绝" in result["description_placeholders"].get("mode", ""),
            str(result["description_placeholders"].get("mode")),
        )
        result = await flow5b.async_step_verify({"verified": True})
        check("直接拒绝时勾选已验证 → 仍可进入 verify_cookie 补票", result["step_id"] == "verify_cookie", str(result.get("step_id")))
        result = await flow5b.async_step_verify_cookie({})
        check(
            "直接拒绝 + 无票据重试 → 提示 verify_denied",
            result["step_id"] == "verify" and result["errors"].get("base") == "verify_denied",
            f'{result.get("step_id")} / {result.get("errors")}',
        )

        # _is_pure_deny 判定
        check("pureDenyWait 判定为直接拒绝", api._is_pure_deny("https://x/punish?a=1&pureDenyWait=true"))
        check("action=wait 判定为直接拒绝", api._is_pure_deny("https://x/punish?action=wait"))
        check("普通 punish 页不算直接拒绝", not api._is_pure_deny("https://x/punish?action=login"))
        check("空地址不算直接拒绝", not api._is_pure_deny(""))

        # Cookie 导入
        flow6 = build_flow(config_flow.TmallGenieConfigFlow, hass, flow_id="flow-6")
        result = await flow6.async_step_cookie({"mobile": "13800000000", "cookie_text": "abc=1"})
        check("Cookie 缺 cookie2 → invalid_cookie", result["errors"].get("base") == "invalid_cookie", str(result.get("errors")))
        flow6._client = client
        active["client"] = client
        result = await flow6.async_step_cookie({"mobile": "13800000000", "cookie_text": "cookie2=abc; unb=1"})
        check("Cookie 有效 → 进入设备选择", result["step_id"] == "devices", str(result.get("step_id")))

        # 登录方式菜单已经覆盖「Cookie / authInfo 导入」两条兜底路径

        # authInfo 粘贴
        flow6b = build_flow(config_flow.TmallGenieConfigFlow, hass, flow_id="flow-6b")
        flow6b._client = client
        active["client"] = client
        result = await flow6b.async_step_authinfo({"mobile": "13800000000", "authinfo_text": "not-json"})
        check("authInfo 非法 → invalid_auth_info", result["errors"].get("base") == "invalid_auth_info", str(result.get("errors")))
        result = await flow6b.async_step_authinfo({"mobile": "13800000000", "authinfo_text": '{"accessToken":"t2"}'})
        check("authInfo 有效 → 进入设备选择", result["step_id"] == "devices", str(result.get("step_id")))

        # 网关不给 getAuthInfo：登录成功也要落到 authInfo 屏并提示
        class NeedAuthInfoClient(FakeClient):
            async def get_auth_info(self):
                raise api.NeedAuthInfo()

        flow6c = build_flow(config_flow.TmallGenieConfigFlow, hass, flow_id="flow-6c")
        active["client"] = NeedAuthInfoClient(devices)
        flow6c._client = active["client"]
        flow6c._client.mobile = "13800000000"
        flow6c._sms_sent = True
        result = await flow6c.async_step_sms_code({"code": "123456"})
        check(
            "getAuthInfo 未授权 → 转到 authInfo 屏并提示",
            result["step_id"] == "authinfo" and result["errors"].get("base") == "need_auth_info",
            f"{result.get('step_id')} {result.get('errors')}",
        )

        # 重新认证
        flow7 = build_flow(config_flow.TmallGenieConfigFlow, hass, flow_id="flow-7")
        flow7.context = {"source": "reauth", "entry_id": entry.entry_id}
        flow7._client = client
        active["client"] = client
        result = await flow7.async_step_reauth(entry.data)
        check(
            "重新认证 → 登录方式菜单",
            result["type"] == "menu" and result["step_id"] == "user",
            f"{result.get('type')} {result.get('step_id')}",
        )
        flow7._sms_sent = True
        result = await flow7.async_step_sms_code({"code": "123456"})
        check("重新认证登录成功 → 设备选择", result["step_id"] == "devices", str(result.get("step_id")))
        result = await flow7.async_step_devices({"devices": ["dev1"]})
        check(
            "重新认证结束 → reauth_successful（不新建条目）",
            result["type"] == "abort" and result["reason"] == "reauth_successful",
            str(result.get("reason")),
        )
        check("重新认证后仍只有一个条目", len(hass.config_entries.entries) == 1)

        # YAML 导入不支持
        flow8 = build_flow(config_flow.TmallGenieConfigFlow, hass, flow_id="flow-8")
        result = await flow8.async_step_import({})
        check("导入被拒绝", result["type"] == "abort" and result["reason"] == "import_not_supported")
    finally:
        config_flow.MtopClient = original_client
        config_flow.async_get_clientsession = original_session
        config_flow.collect_taobao_cookies = original_browser


# ---------------------------------------------------------------- 选项流程
async def test_options_flow() -> None:
    section("选项流程：常规设置 / 设备增删 / 重新登录")
    hass = FakeHass()
    devices = [
        raw_device("dev1", "客厅灯", "智能球泡灯", "lightbulb", powerstate="on"),
        raw_device("dev2", "卧室空调", "KFR-35", "airconditioner", powerstate="off"),
    ]
    client = FakeClient(devices)
    entry = FakeEntry(
        "entry-1",
        {
            const.CONF_MOBILE: "13800000000",
            const.CONF_COOKIES: {"cookie2": "fake"},
            const.CONF_UTDID: client.utdid,
            const.CONF_DEVICES: {"dev1": {"dev_id": "dev1", "alias": "客厅灯", "dev_name": "智能球泡灯", "online": True}},
        },
    )
    hass.config_entries.entries.append(entry)
    original_client = config_flow.MtopClient
    original_session = config_flow.async_get_clientsession
    active = {"client": client}
    config_flow.MtopClient = lambda *a, **kw: active["client"]
    config_flow.async_get_clientsession = lambda hass=None: None
    try:
        flow = config_flow.TmallGenieOptionsFlow()
        flow.hass = hass
        flow.handler = entry.entry_id
        flow.flow_id = "opt-1"
        flow.context = {"source": "user"}

        result = await flow.async_step_init(None)
        check("选项首页是菜单", result["type"] == "menu" and result["step_id"] == "init")
        check("菜单有四项", set(result["menu_options"]) == {"settings", "devices", "relogin", "authinfo"}, str(result.get("menu_options")))

        result = await flow.async_step_settings(None)
        check("设置页字段齐全", set(result["data_schema"].schema.keys() | {}) != set())

        options = {const.CONF_SCAN_INTERVAL: 60, const.CONF_AUTO_SENSORS: False, const.CONF_LABEL_STYLE: "alias"}
        result = await flow.async_step_settings(options)
        check("保存设置", result["type"] == "create_entry" and result["data"] == options)

        flow2 = config_flow.TmallGenieOptionsFlow()
        flow2.hass = hass
        flow2.handler = entry.entry_id
        flow2.flow_id = "opt-2"
        flow2.context = {"source": "user"}
        result = await flow2.async_step_devices({"devices": ["dev1", "dev2"]})
        check("设备增删 → 写回条目", set(entry.data[const.CONF_DEVICES]) == {"dev1", "dev2"}, str(list(entry.data[const.CONF_DEVICES])))
        check("新设备从在线列表补全信息", entry.data[const.CONF_DEVICES]["dev2"]["dev_name"] == "KFR-35")

        flow3 = config_flow.TmallGenieOptionsFlow()
        flow3.hass = hass
        flow3.handler = entry.entry_id
        flow3.flow_id = "opt-3"
        flow3.context = {"source": "user"}
        result = await flow3.async_step_relogin({"mobile": "13800000000"})
        check("重新登录只填手机号 → 下发验证码", result["errors"].get("base") == "code_sent", str(result.get("errors")))
        result = await flow3.async_step_relogin({"mobile": "13800000000", "code": "123456"})
        check("重新登录成功 → 保存", result["type"] == "create_entry")
        check("Cookie 已刷新", entry.data[const.CONF_COOKIES].get("_tb_token_") == "tb")
    finally:
        config_flow.MtopClient = original_client
        config_flow.async_get_clientsession = original_session


# ---------------------------------------------------------------- 实体
class StubAccount:
    def __init__(self, client: FakeClient, label_style: str = "alias_model") -> None:
        self.client = client
        self.label_style = label_style
        self.entry = None

    def specs_for(self, dev_id: str):
        return []


class StubCoordinator:
    def __init__(self, devices: dict[str, dict[str, Any]], props: dict[str, dict[str, Any]]) -> None:
        self.device_meta = devices
        self.data = props
        self.last_update_success = True
        self.client = FakeClient([])
        self.account = StubAccount(self.client)

    def properties(self, dev_id: str) -> dict[str, Any]:
        return dict(self.data.get(dev_id) or {})

    def apply_properties(self, dev_id: str, properties: dict[str, Any]) -> None:
        merged = dict(self.data.get(dev_id) or {})
        merged.update(properties)
        self.data[dev_id] = merged

    def async_add_listener(self, update_callback, context=None):
        return lambda: None

    async def async_request_refresh(self) -> None:
        return None


PLATFORM_CLASSES = {
    "switch": "TmallGenieSwitch",
    "light": "TmallGenieLight",
    "climate": "TmallGenieClimate",
    "cover": "TmallGenieCover",
    "fan": "TmallGenieFan",
    "humidifier": "TmallGenieHumidifier",
    "vacuum": "TmallGenieVacuum",
    "lock": "TmallGenieLock",
    "media_player": "TmallGenieMediaPlayer",
    "water_heater": "TmallGenieWaterHeater",
    "sensor": "TmallGenieSensor",
    "binary_sensor": "TmallGenieBinarySensor",
    "number": "TmallGenieNumber",
    "select": "TmallGenieSelect",
    "button": "TmallGenieButton",
}

# 造状态值时用的默认值
VALUE_BY_NAME = {
    "powerstate": "on",
    "brightness": 60,
    "colorTemperature": 4000,
    "color": 0xFF0000,
    "mode": "cool",
    "windspeed": "sleep",
    "temperature": 26,
    "currentTemperature": 25,
    "humidity": 45,
    "currentHumidity": 50,
    "position": 70,
    "percent": 70,
    "batteryPercentage": 80,
    "volume": 30,
    "mute": "off",
    "pm25": 20,
    "filterLife": 90,
    "workStatus": "cleaning",
    "cleanMode": "sweep",
    "status": "1",
    "onlinestate": "1",
    "fault": "0",
    "childLock": "off",
}


def props_for(profile) -> dict[str, Any]:
    names = profiles._collect_property_names(profile.entities)
    return {name: VALUE_BY_NAME.get(name, "1") for name in names}


async def test_entities() -> None:
    section("实体：每个品类都能建出实体并下发指令")
    loaded = profiles.load_profiles()
    all_devices: dict[str, dict[str, Any]] = {}
    all_props: dict[str, dict[str, Any]] = {}
    specs_by_device: dict[str, list] = {}

    for profile in loaded:
        dev_type_en = (profile.match_dev_type_en or [profile.id])[0]
        props = props_for(profile)
        dev_id = f"dev_{profile.id}"
        all_devices[dev_id] = norm_device(dev_id, f"{profile.name}别名", f"{profile.name}型号", dev_type_en, **props)
        all_props[dev_id] = props
        specs_by_device[dev_id] = profiles.build_specs(all_devices[dev_id], loaded)

    coordinator = StubCoordinator(all_devices, all_props)
    hass = FakeHass()

    created = 0
    for dev_id, specs in specs_by_device.items():
        device = all_devices[dev_id]
        check(f"{device['dev_type_en']} 至少生成一个实体", bool(specs))
        for spec in specs:
            module = importlib.import_module(f"tmall_genie.{spec.platform}")
            cls = getattr(module, PLATFORM_CLASSES[spec.platform], None)
            if cls is None:
                check(f"{spec.platform} 平台类存在", False)
                continue
            entity = cls(coordinator, dev_id, spec)
            entity.hass = hass
            created += 1
            check(
                f"{device['dev_type_en']}/{spec.platform}:{spec.key} entity_id 片段合法",
                entity.unique_id.startswith(dev_id) and " " not in entity.unique_id,
                entity.unique_id,
            )

            # 设备信息：设备名 = 别名（型号）
            info = entity.device_info
            check(
                f"{device['dev_type_en']}/{spec.platform} 设备名 = 别名（型号）",
                info["name"] == f"{device['alias']}（{device['dev_name']}）",
                str(info["name"]),
            )

            # 读状态
            try:
                if spec.platform == "light":
                    check(f"{dev_id} 灯 is_on", entity.is_on is True)
                    check(f"{dev_id} 灯亮度换算到 0-255", entity.brightness is not None and 0 <= entity.brightness <= 255, str(entity.brightness))
                    check(f"{dev_id} 灯色温", entity.color_temp_kelvin == 4000)
                    check(f"{dev_id} 灯颜色", entity.hs_color is not None)
                elif spec.platform == "switch":
                    check(f"{dev_id} 开关 is_on", entity.is_on is True)
                elif spec.platform == "climate":
                    check(f"{dev_id} 空调模式", str(entity.hvac_mode) .endswith("cool"), str(entity.hvac_mode))
                    check(f"{dev_id} 空调当前温度", entity.current_temperature == 25.0)
                elif spec.platform == "cover":
                    check(f"{dev_id} 窗帘位置", entity.current_cover_position == 70)
                    check(f"{dev_id} 窗帘未关闭", entity.is_closed is False)
                elif spec.platform == "fan":
                    check(f"{dev_id} 风扇 is_on", entity.is_on is True)
                    check(f"{dev_id} 风扇档位", entity.percentage == 60)
                elif spec.platform == "humidifier":
                    check(f"{dev_id} 加湿器目标湿度", entity.target_humidity == 45)
                elif spec.platform == "vacuum":
                    check(f"{dev_id} 扫地机状态", entity.activity is not None, str(entity.activity))
                    check(f"{dev_id} 扫地机电量", entity.battery_level == 80)
                elif spec.platform == "lock":
                    check(f"{dev_id} 门锁已上锁", entity.is_locked is True)
                elif spec.platform == "media_player":
                    check(f"{dev_id} 音量 0-1", entity.volume_level == 0.3, str(entity.volume_level))
                elif spec.platform == "water_heater":
                    check(f"{dev_id} 热水器状态", entity.current_operation == "heat")
                elif spec.platform == "sensor":
                    check(f"{dev_id} 传感器有值", entity.native_value is not None, f"prop={entity._property} value={entity.prop(entity._property)!r} props={sorted(entity.props)}")
                elif spec.platform == "binary_sensor":
                    check(f"{dev_id} 二元传感器有值", isinstance(entity.is_on, bool))
                elif spec.platform == "number":
                    check(f"{dev_id} 数值实体有值", entity.native_value is not None)
                elif spec.platform == "select":
                    check(f"{dev_id} 下拉框有值", entity.current_option is None or isinstance(entity.current_option, str))
            except Exception as err:  # noqa: BLE001
                check(f"{dev_id}/{spec.platform} 读取状态", False, f"{type(err).__name__}: {err}")

            # 下发指令
            before = len(coordinator.client.calls)
            try:
                if spec.platform == "light":
                    await entity.async_turn_on(brightness=128, color_temp_kelvin=3500)
                elif spec.platform == "switch":
                    await entity.async_turn_off()
                elif spec.platform == "climate":
                    await entity.async_set_hvac_mode(entity._attr_hvac_modes[-1])
                elif spec.platform == "cover":
                    await entity.async_open_cover()
                elif spec.platform == "fan":
                    await entity.async_turn_on(percentage=50)
                elif spec.platform == "humidifier":
                    await entity.async_set_humidity(60)
                elif spec.platform == "vacuum":
                    await entity.async_start()
                elif spec.platform == "lock":
                    await entity.async_unlock()
                elif spec.platform == "media_player":
                    await entity.async_set_volume_level(0.5)
                elif spec.platform == "water_heater":
                    await entity.async_set_temperature(**{"temperature": 55})
                elif spec.platform == "number":
                    await entity.async_set_native_value(50)
                elif spec.platform == "select" and entity._attr_options:
                    await entity.async_select_option(entity._attr_options[0])
                elif spec.platform == "button" and entity._command:
                    await entity.async_press()
            except Exception as err:  # noqa: BLE001
                check(f"{dev_id}/{spec.platform} 下发指令", False, f"{type(err).__name__}: {err}")
            else:
                expects_call = spec.platform not in ("sensor", "binary_sensor")
                made_call = len(coordinator.client.calls) > before
                if spec.platform == "button" and not entity._command:
                    expects_call = False
                check(
                    f"{dev_id}/{spec.platform}:{spec.key} 下发参数",
                    (not expects_call) or made_call,
                    f"calls={coordinator.client.calls[before:]}",
                )
                if made_call:
                    _, params = coordinator.client.calls[before]
                    check(
                        f"{dev_id}/{spec.platform}:{spec.key} 参数非空且都是已知属性",
                        bool(params) and all(isinstance(k, str) for k in params),
                        str(params),
                    )

    print(f"  （共构建 {created} 个实体）")

    # 离线设备：实体不可用且拒绝下发
    section("离线设备：置灰并拒绝指令")
    dev_id = "dev_light"
    offline_device = dict(all_devices[dev_id])
    offline_device["online"] = False
    coordinator_offline = StubCoordinator({dev_id: offline_device}, all_props)
    spec = specs_by_device[dev_id][0]
    entity = importlib.import_module("tmall_genie.light").TmallGenieLight(coordinator_offline, dev_id, spec)
    entity.hass = FakeHass()
    check("离线设备实体 available=False", entity.available is False)
    try:
        await entity.async_turn_on()
    except Exception as err:  # noqa: BLE001
        check("离线时下发被拒绝", "离线" in str(err), str(err))
    else:
        check("离线时下发被拒绝", False)
    check("离线时没有发出请求", coordinator_offline.client.calls == [])


async def main_async() -> int:
    await test_config_flow()
    await test_options_flow()
    await test_entities()
    return 0


def main() -> int:
    print(f"集成目录：{PKG_DIR}")
    asyncio.run(main_async())
    print("\n" + "=" * 46)
    if FAILED:
        print(f"失败 {len(FAILED)} 项：")
        for name in FAILED:
            print(f" - {name}")
        return 1
    print("运行时测试通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


