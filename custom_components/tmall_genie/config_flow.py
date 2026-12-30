"""配置流程：手机号 + 短信验证码登录 → 选择「精灵家」设备 → 生成账号条目.

与 App 的登录过程一一对应：

* 第一屏填手机号提交 → 下发短信验证码（同一屏再填验证码提交即登录）；
  也可以直接填密码，走「账号密码登录」；
* 已有淘宝登录态可以用 Cookie 导入（对应 App 里「淘宝快捷登录」在服务端的等价做法）；
* 登录成功后拉「精灵家-全部设备」，多选后按「一个账号一个条目」建集成；
  同一手机号再次添加时，新选的设备并入原有条目，不会重复建条目。
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    ApiError,
    AuthError,
    MtopClient,
    NeedAuthInfo,
    NeedVerify,
    TmallGenieError,
    cookie_to_string,
    device_label,
    gen_utdid,
    normalize_device,
    parse_cookie_string,
)
from .browser_cookie import (
    collect_taobao_cookies,
    describe as describe_browser_jar,
    is_fresh as jar_is_fresh,
)
from .const import (
    CONF_AUTH_INFO,
    CONF_AUTO_SENSORS,
    CONF_COOKIES,
    CONF_DEVICES,
    CONF_LABEL_STYLE,
    CONF_MOBILE,
    CONF_NICK,
    CONF_SCAN_INTERVAL,
    CONF_SID,
    CONF_USER_ID,
    CONF_UTDID,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    LABEL_STYLE_ALIAS_MODEL,
    LABEL_STYLES,
    MAX_DEVICES_PER_ENTRY,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

CONF_CODE = "code"
CONF_PASSWORD = "password"
CONF_COOKIE_TEXT = "cookie_text"
CONF_VERIFIED = "verified"
CONF_USE_COOKIE = "use_cookie"
CONF_USE_IMPORT = "use_import"
CONF_USE_AUTHINFO = "use_authinfo"
CONF_AUTHINFO_TEXT = "authinfo_text"
CONF_VERIFY_COOKIE = "verify_cookie"
CONF_X5SEC = "x5sec"

LABEL_STYLE_NAMES = {
    "alias_model": "别名（型号）",
    "alias": "只用别名",
    "model": "只用型号",
}

# 设备信息里需要长期保存的字段（丢掉 raw / feature 这类大对象）
DEVICE_KEEP_KEYS = (
    "dev_id",
    "uuid",
    "alias",
    "dev_name",
    "dev_type",
    "dev_type_en",
    "product_key",
    "model",
    "brand",
    "icon",
    "skill_id",
    "is_controllable",
    "mac",
    "platform",
    "online",
    "properties",
    "area",
    "zone",
)


def _pack_device(device: dict[str, Any]) -> dict[str, Any]:
    return {key: device.get(key) for key in DEVICE_KEEP_KEYS if device.get(key) is not None}


def _valid_mobile(value: str) -> bool:
    digits = "".join(ch for ch in value if ch.isdigit())
    return len(digits) == 11 and digits.startswith("1")


def _mobile_schema(mobile: str = "") -> vol.Schema:
    """第一步：只填手机号（对应 App 里「输入手机号」那一屏）."""
    field = (
        vol.Required(CONF_MOBILE, default=mobile)
        if mobile
        else vol.Required(CONF_MOBILE)
    )
    return vol.Schema({field: TextSelector(TextSelectorConfig(type=TextSelectorType.TEL))})


def _code_schema() -> vol.Schema:
    """第二步：只填短信验证码（对应 App 里「输入验证码」那一屏）."""
    return vol.Schema(
        {vol.Required(CONF_CODE): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT))}
    )


def _password_schema(mobile: str = "") -> vol.Schema:
    """账号密码登录：手机号 + 密码（密码按 App 的 RSA 方案加密后发送）."""
    field = (
        vol.Required(CONF_MOBILE, default=mobile)
        if mobile
        else vol.Required(CONF_MOBILE)
    )
    return vol.Schema(
        {
            field: TextSelector(TextSelectorConfig(type=TextSelectorType.TEL)),
            vol.Required(CONF_PASSWORD): TextSelector(
                TextSelectorConfig(type=TextSelectorType.PASSWORD)
            ),
        }
    )



def _relogin_schema(mobile: str = "") -> vol.Schema:
    """重新登录：手机号 + （验证码 或 密码）二选一."""
    field = (
        vol.Required(CONF_MOBILE, default=mobile)
        if mobile
        else vol.Required(CONF_MOBILE)
    )
    return vol.Schema(
        {
            field: TextSelector(TextSelectorConfig(type=TextSelectorType.TEL)),
            vol.Optional(CONF_CODE): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
            vol.Optional(CONF_PASSWORD): TextSelector(
                TextSelectorConfig(type=TextSelectorType.PASSWORD)
            ),
        }
    )


class TmallGenieConfigFlow(ConfigFlow, domain=DOMAIN):
    """添加天猫精灵账号."""

    VERSION = 1

    def __init__(self) -> None:
        self._client: MtopClient | None = None
        self._mobile: str = ""
        # 记住这次用的密码：风控后重试时直接复用，避免再让用户重输
        self._password: str = ""
        # 记住这次提交的短信验证码：风控后重试时直接复用
        self._last_code: str = ""
        self._sms_sid: str | None = None
        self._sms_sent: bool = False
        self._verify_url: str | None = None
        self._verify_denied: bool = False
        # 本机浏览器（Firefox/Chrome/Edge）读到的整套淘宝 Cookie + 说明
        self._browser_jar: dict[str, str] = {}
        self._browser_note: str = ""
        # 自动读票只自动重放一次，避免失败后来回跳
        self._auto_jar_tried: bool = False
        self._retry_step: str = "sms_code"
        self._authinfo_error: str | None = None
        self._devices: dict[str, dict[str, Any]] = {}
        self._entry: ConfigEntry | None = None
        self._existing_devices: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------ 工具
    def _new_client(
        self, *, utdid: str | None = None, cookies: dict[str, str] | None = None
    ) -> MtopClient:
        self._client = MtopClient(
            async_get_clientsession(self.hass),
            cookies=cookies,
            utdid=utdid or gen_utdid(),
        )
        return self._client

    def _client_or_new(self) -> MtopClient:
        if self._client is not None:
            return self._client
        entry = self._entry
        if entry is not None:
            return self._new_client(
                utdid=entry.data.get(CONF_UTDID),
                cookies=dict(entry.data.get(CONF_COOKIES) or {}),
            )
        return self._new_client()

    async def _async_collect_devices(self) -> None:
        """登录成功后：取 IoT 凭据 + 精灵家全部设备."""
        client = self._client_or_new()
        await client.get_auth_info()
        devices: dict[str, dict[str, Any]] = {}
        for item in await client.list_devices():
            device = normalize_device(item)
            if device["dev_id"]:
                devices[device["dev_id"]] = device
        self._devices = devices

    # ------------------------------------------------------------ 风控自动重试
    async def _async_with_retry(self, factory) -> Any:
        """被淘宝风控拦下时自动重试：换 utdid 再试一次，仍被拦才交给用户。

        ``factory(client)`` 返回一个 awaitable。对应 App 里「重新点一次登录」的动作，
        换设备指纹（utdid）能绕掉一部分因为短时间多次请求导致的临时拦截。
        """
        last: NeedVerify | None = None
        for attempt in range(2):
            client = self._new_client()
            if self._mobile:
                client.mobile = self._mobile
            try:
                return await factory(client)
            except NeedVerify as err:
                last = err
                _LOGGER.debug("第 %s 次登录被风控拦下：%s", attempt + 1, err)
                if attempt == 0:
                    await asyncio.sleep(3)
                    continue
                raise
        if last is not None:
            raise last
        raise TmallGenieError("登录重试失败")

    # ------------------------------------------------------------ 第一屏：选登录方式
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """登录方式菜单（与 App 的登录页一致：验证码 / 密码，另加两种兜底）."""
        return self.async_show_menu(
            step_id="user",
            menu_options=["password", "sms", "authinfo", "cookie"],
            description_placeholders={"mobile": self._mobile},
        )

    # ------------------------------------------------------------ 短信验证码登录
    async def async_step_sms(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """第一屏：输入手机号，提交即下发验证码."""
        errors: dict[str, str] = {}
        if user_input is not None:
            mobile = str(user_input.get(CONF_MOBILE) or "").strip()
            if not _valid_mobile(mobile):
                errors[CONF_MOBILE] = "invalid_mobile"
            else:
                self._mobile = mobile
                client = self._client_or_new()
                client.mobile = mobile
                try:
                    data = await self._async_with_retry(lambda c: c.sms_send(mobile))
                except NeedVerify as err:
                    self._retry_step = "sms"
                    self._verify_url = err.url
                    self._verify_denied = err.denied
                    return await self.async_step_verify()
                except ApiError as err:
                    _LOGGER.warning("下发验证码失败：%s", err)
                    errors["base"] = "sms_failed"
                except TmallGenieError as err:
                    _LOGGER.warning("下发验证码异常：%s", err)
                    errors["base"] = "cannot_connect"
                else:
                    self._sms_sid = str(data.get("smsSid") or "") or None
                    self._sms_sent = True
                    return await self.async_step_sms_code()

        return self.async_show_form(
            step_id="sms",
            data_schema=_mobile_schema(self._mobile),
            errors=errors,
            description_placeholders={"mobile": self._mobile},
        )

    async def async_step_sms_code(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """第二屏：输入收到的短信验证码完成登录."""
        errors: dict[str, str] = {}
        if not self._sms_sent:
            return await self.async_step_sms()
        if user_input is not None:
            code = str(user_input.get(CONF_CODE) or "").strip()
            if not code:
                errors[CONF_CODE] = "empty_code"
            else:
                self._last_code = code
                client = self._client_or_new()
                client.mobile = self._mobile
                try:
                    await client.sms_login(self._mobile, code, sms_sid=self._sms_sid)
                    await self._async_collect_devices()
                except NeedVerify as err:
                    self._retry_step = "sms_code"
                    self._verify_url = err.url
                    self._verify_denied = err.denied
                    return await self.async_step_verify()
                except NeedAuthInfo:
                    self._authinfo_error = "need_auth_info"
                    return await self.async_step_authinfo()
                except ApiError as err:
                    _LOGGER.debug("验证码登录失败：%s", err)
                    errors["base"] = "invalid_code"
                except TmallGenieError as err:
                    _LOGGER.warning("验证码登录异常：%s", err)
                    errors["base"] = "cannot_connect"
                else:
                    return await self.async_step_devices()

        return self.async_show_form(
            step_id="sms_code",
            data_schema=_code_schema(),
            errors=errors,
            description_placeholders={"mobile": self._mobile},
        )

    # ------------------------------------------------------------ 账号密码登录
    async def async_step_password(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """手机号 + 密码登录（密码加密方式与 App 相同）."""
        errors: dict[str, str] = {}
        if user_input is not None:
            mobile = str(user_input.get(CONF_MOBILE) or self._mobile).strip()
            password = str(user_input.get(CONF_PASSWORD) or "")
            if not _valid_mobile(mobile):
                errors[CONF_MOBILE] = "invalid_mobile"
            elif not password:
                errors[CONF_PASSWORD] = "empty_password"
            else:
                self._mobile = mobile
                self._password = password
                client = self._client_or_new()
                client.mobile = mobile
                try:
                    await self._async_with_retry(
                        lambda c: c.password_login(mobile, password)
                    )
                    await self._async_collect_devices()
                except NeedVerify as err:
                    self._retry_step = "password"
                    self._verify_url = err.url
                    self._verify_denied = err.denied
                    return await self.async_step_verify()
                except NeedAuthInfo:
                    self._authinfo_error = "need_auth_info"
                    return await self.async_step_authinfo()
                except ApiError as err:
                    _LOGGER.debug("密码登录失败：%s", err)
                    errors["base"] = "invalid_auth"
                except TmallGenieError as err:
                    _LOGGER.warning("密码登录异常：%s", err)
                    errors["base"] = "cannot_connect"
                else:
                    return await self.async_step_devices()

        return self.async_show_form(
            step_id="password",
            data_schema=_password_schema(self._mobile),
            errors=errors,
            description_placeholders={"mobile": self._mobile},
        )

    # ------------------------------------------------------------ 风控验证
    def _verify_form(self, errors: dict[str, str]) -> ConfigFlowResult:
        """「需要完成淘宝安全验证」：只留一个按钮式链接和一个「已完成验证」勾选."""
        if self._verify_url:
            link = f"[▶ 点此在新页面打开淘宝安全验证]({self._verify_url})"
        else:
            link = "（这次服务端没有返回验证地址：可能是被判定为直接拒绝，稍等一会儿再试）"
        return self.async_show_form(
            step_id="verify",
            data_schema=vol.Schema(
                {vol.Required(CONF_VERIFIED, default=False): BooleanSelector()}
            ),
            errors=errors,
            description_placeholders={
                "link": link,
                "url": self._verify_url or "（无）",
                "mobile": self._mobile,
                "mode": "直接拒绝（无滑块，需等冷却）"
                if self._verify_denied
                else "需要滑块/验证码",
            },
        )

    async def async_step_verify(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """淘宝风控要求人机校验：先在新页面过验证，再勾选「已完成验证」进入下一步."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input.get(CONF_VERIFIED):
                # 下一步自动把这次登录已经拿到的 Cookie 摆出来，只需补 x5sec
                return await self.async_step_verify_cookie()
            errors["base"] = "verify_not_done"

        return self._verify_form(errors)

    async def _async_read_browser_jar(self) -> tuple[dict[str, str], str]:
        """读本机浏览器的淘宝 Cookie（读文件放到执行器里跑，别堵事件循环）."""
        if self._browser_jar or self._browser_note:
            return self._browser_jar, self._browser_note
        runner = getattr(self.hass, "async_add_executor_job", None)
        try:
            if runner is not None:
                jar, note = await runner(collect_taobao_cookies)
            else:
                jar, note = collect_taobao_cookies()
        except Exception as err:  # noqa: BLE001 - 读不到就退回手工粘贴，绝不中断流程
            _LOGGER.debug("读取本机浏览器 Cookie 失败：%s", err)
            jar, note = {}, ""
        self._browser_jar, self._browser_note = dict(jar or {}), note or ""
        return self._browser_jar, self._browser_note

    async def async_step_verify_cookie(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """「已完成验证」后的新界面：自动读本机浏览器的会话票据，直接登录.

        ``x5sec`` 这张放行票在「过验证的那个浏览器会话」里，配套的是 ``_m_h5_tk``
        签名 token 与 ``sgcookie`` / ``unb`` / ``cookie2`` 这些会话标记。

        **设备指纹不动**（v1.4.2 回滚）：实测把发请求的 utdid 换成浏览器的 ``cna``
        之后，服务端一直返回「拒绝服务」。所以这里只取票据与签名 token，
        ``cna`` 会被 ``update_cookies()`` 直接丢弃，``utdid`` 始终是集成自己那套。

        票新鲜（8 小时内）时**全自动**：进这一屏就直接重放，用户什么都不用粘；
        自动化失败或读不到，才显示下面这个可编辑的表单兜底。
        """
        errors: dict[str, str] = {}
        client = self._client_or_new()
        jar, note = await self._async_read_browser_jar()

        if user_input is not None:
            merged = parse_cookie_string(str(user_input.get(CONF_VERIFY_COOKIE) or ""))
            x5 = str(user_input.get(CONF_X5SEC) or "").strip()
            if x5:
                if "=" in x5:
                    merged.update(parse_cookie_string(x5))
                else:
                    merged["x5sec"] = x5
            if merged:
                merged = {
                    name: value
                    for name, value in merged.items()
                    if (name or "").strip().lower() != "cna"
                }
            if merged:
                client.update_cookies(merged)
                _LOGGER.debug(
                    "并入 Cookie %s 项，x5sec=%s",
                    len(merged),
                    "有" if client.has_verify_pass else "无",
                )
            return await self._async_retry_after_verify(errors)

        # ① 本机浏览器里有新鲜的票 → 直接自动重放（只试一次，失败就落到表单）
        if jar and jar_is_fresh(jar) and not self._auto_jar_tried:
            self._auto_jar_tried = True
            _LOGGER.info("已自动读取本机浏览器淘宝 Cookie（%s），直接重放登录", note)
            client.update_cookies(jar)
            return await self._async_retry_after_verify(errors)

        # ② 兜底：把「本次登录拿到的」和「本机浏览器的」合并好摆出来，可改可覆盖
        merged_defaults = {
            name: value
            for name, value in {**client.cookies, **jar}.items()
            if (name or "").strip().lower() != "cna"  # 浏览器设备号不参与请求
        }
        return self.async_show_form(
            step_id="verify_cookie",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_VERIFY_COOKIE, default=cookie_to_string(merged_defaults)
                    ): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.TEXT, multiline=True)
                    ),
                    vol.Optional(CONF_X5SEC): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.TEXT)
                    ),
                }
            ),
            errors=errors,
            description_placeholders={
                "count": str(len(merged_defaults)),
                "has_x5sec": "已带上" if merged_defaults.get("x5sec") else "还没有",
                "browser": describe_browser_jar(jar, note),
            },
        )

    async def _async_retry_after_verify(
        self, errors: dict[str, str]
    ) -> ConfigFlowResult:
        """用**同一个**客户端重放原来的登录请求（Cookie 已在上一屏合并好）.

        两条硬性要求（也是这个界面之前来回跳的根因）：
        * 验证结果只对「发起验证的那个会话」有效，所以必须复用同一个 client
          （同 utdid、同 cookie jar），新开客户端等于换了一台设备，必被再拦；
        * 重放失败时就地显示中文原因并停住，不在「验证屏 ↔ 登录屏」之间来回跳。
        """
        step = self._retry_step
        client = self._client_or_new()
        client.mobile = self._mobile
        try:
            if step == "password":
                if not self._password:
                    # 没记录到密码（极端情况）：只能回密码屏重填
                    return await self.async_step_password(None)
                await client.password_login(self._mobile, self._password)
            elif step == "sms":
                # 拦在「下发验证码」这一步：重新下发，然后正常去填码
                await client.sms_send(self._mobile)
                return await self.async_step_sms_code(None)
            else:
                if not self._last_code:
                    # 没记录到验证码：回验证码屏重新填
                    return await self.async_step_sms_code(None)
                await client.sms_login(
                    self._mobile, self._last_code, sms_sid=self._sms_sid
                )
            await self._async_collect_devices()
        except NeedVerify as err:
            self._verify_url = err.url or self._verify_url
            self._verify_denied = err.denied
            errors["base"] = "verify_denied" if err.denied else "verify_still_blocked"
            return self._verify_form(errors)
        except NeedAuthInfo:
            self._authinfo_error = "need_auth_info"
            return await self.async_step_authinfo()
        except ApiError as err:
            _LOGGER.debug("验证后重试登录失败：%s", err)
            errors["base"] = "invalid_auth"
            return self._verify_form(errors)
        except TmallGenieError as err:
            _LOGGER.warning("验证后重试登录异常：%s", err)
            errors["base"] = "cannot_connect"
            return self._verify_form(errors)
        return await self.async_step_devices()

    # ------------------------------------------------------------ Cookie 导入
    async def async_step_cookie(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """导入已有淘宝登录态（App「快捷登录」的服务端等价做法）."""
        errors: dict[str, str] = {}
        if user_input is not None:
            mobile = str(user_input.get(CONF_MOBILE) or "").strip()
            cookies = parse_cookie_string(str(user_input.get(CONF_COOKIE_TEXT) or ""))
            if not _valid_mobile(mobile):
                errors[CONF_MOBILE] = "invalid_mobile"
            elif not cookies.get("cookie2") and not cookies.get("unb"):
                errors["base"] = "invalid_cookie"
            else:
                self._mobile = mobile
                client = self._new_client(cookies=cookies)
                client.mobile = mobile
                try:
                    await self._async_collect_devices()
                except AuthError:
                    errors["base"] = "invalid_cookie"
                except NeedVerify as err:
                    self._verify_url = err.url
                    self._verify_denied = err.denied
                    return await self.async_step_verify()
                except NeedAuthInfo:
                    self._authinfo_error = "need_auth_info"
                    return await self.async_step_authinfo()
                except TmallGenieError as err:
                    _LOGGER.warning("导入 Cookie 失败：%s", err)
                    errors["base"] = "cannot_connect"
                else:
                    return await self.async_step_devices()

        return self.async_show_form(
            step_id="cookie",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_MOBILE, default=self._mobile or vol.UNDEFINED): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.TEL)
                    ),
                    vol.Required(CONF_COOKIE_TEXT): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.TEXT, multiline=True)
                    ),
                }
            ),
            errors=errors,
        )

    # ------------------------------------------------------------ authInfo 导入
    async def async_step_authinfo(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """粘贴 App 抓包得到的 authInfo（H5 网关拿不到 getAuthInfo 时用）."""
        errors: dict[str, str] = {}
        if user_input is not None:
            mobile = str(user_input.get(CONF_MOBILE) or self._mobile).strip()
            if not _valid_mobile(mobile):
                errors[CONF_MOBILE] = "invalid_mobile"
            else:
                self._mobile = mobile
                client = self._client_or_new()
                client.mobile = mobile
                try:
                    client.set_auth_info(str(user_input.get(CONF_AUTHINFO_TEXT) or ""))
                    await self._async_collect_devices()
                except AuthError as err:
                    _LOGGER.debug("authInfo 不可用：%s", err)
                    errors["base"] = "invalid_auth_info"
                except NeedVerify as err:
                    self._verify_url = err.url
                    self._verify_denied = err.denied
                    return await self.async_step_verify()
                except TmallGenieError as err:
                    _LOGGER.warning("用 authInfo 取设备失败：%s", err)
                    errors["base"] = "cannot_connect"
                else:
                    return await self.async_step_devices()
        elif self._authinfo_error:
            errors["base"] = self._authinfo_error
            self._authinfo_error = None

        return self.async_show_form(
            step_id="authinfo",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_MOBILE, default=self._mobile or vol.UNDEFINED): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.TEL)
                    ),
                    vol.Required(CONF_AUTHINFO_TEXT): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.TEXT, multiline=True)
                    ),
                }
            ),
            errors=errors,
            description_placeholders={"mobile": self._mobile or "手机号"},
        )

    async def async_step_import(self, user_input: dict[str, Any]) -> ConfigFlowResult:
        """不支持 YAML 导入."""
        return self.async_abort(reason="import_not_supported")

    # ------------------------------------------------------------ 第二屏：选设备
    async def async_step_devices(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """列出「精灵家-全部设备」，多选要接入的设备."""
        errors: dict[str, str] = {}
        client = self._client_or_new()

        if user_input is not None:
            # 流程被中断/恢复时先补拉一次设备列表，避免选中的设备找不到
            if not self._devices:
                try:
                    await self._async_collect_devices()
                except TmallGenieError as err:
                    _LOGGER.debug("补拉设备列表失败：%s", err)
            selected = [str(v) for v in (user_input.get(CONF_DEVICES) or [])]
            if not selected:
                errors["base"] = "no_device"
            elif len(selected) > MAX_DEVICES_PER_ENTRY:
                errors["base"] = "too_many_devices"
            elif not any(dev_id in self._devices for dev_id in selected):
                errors["base"] = "cannot_connect"
            else:
                return await self._async_finish(selected, client)

        options = [
            SelectOptionDict(
                value=dev_id,
                label=device_label(device)
                + ("" if device.get("online", True) else "（离线）")
                + (f" · {device.get('dev_type')}" if device.get("dev_type") else ""),
            )
            for dev_id, device in self._devices.items()
        ]
        default = [d for d in self._devices if d not in self._existing_devices]

        return self.async_show_form(
            step_id="devices",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_DEVICES, default=default): SelectSelector(
                        SelectSelectorConfig(
                            options=options,
                            multiple=True,
                            mode=SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
            errors=errors,
            description_placeholders={
                "mobile": self._mobile,
                "count": str(len(self._devices)),
            },
        )

    async def _async_finish(
        self, selected: list[str], client: MtopClient
    ) -> ConfigFlowResult:
        """写配置条目；同手机号已有条目时把设备并进去."""
        packed = {
            dev_id: _pack_device(self._devices[dev_id])
            for dev_id in selected
            if dev_id in self._devices
        }
        mobile = self._mobile or client.mobile or ""

        entry = self._entry
        if entry is None:
            await self.async_set_unique_id(mobile or None)
            for candidate in self._async_current_entries(include_ignore=False):
                if mobile and candidate.unique_id == mobile:
                    entry = candidate
                    self._existing_devices = dict(candidate.data.get(CONF_DEVICES) or {})
                    break

        if entry is None:
            return self.async_create_entry(
                title=f"天猫精灵（{mobile}）",
                data={
                    CONF_MOBILE: self._mobile,
                    CONF_COOKIES: dict(client.cookies),
                    CONF_UTDID: client.utdid,
                    CONF_NICK: client.nick,
                    CONF_USER_ID: client.user_id,
                    CONF_SID: client.sid,
                    CONF_AUTH_INFO: client.auth_info,
                    CONF_DEVICES: packed,
                },
            )

        data = dict(entry.data)
        merged = dict(self._existing_devices)
        merged.update(packed)
        data.update(
            {
                CONF_COOKIES: dict(client.cookies),
                CONF_NICK: client.nick or data.get(CONF_NICK),
                CONF_USER_ID: client.user_id or data.get(CONF_USER_ID),
                CONF_SID: client.sid or data.get(CONF_SID),
                CONF_AUTH_INFO: client.auth_info or data.get(CONF_AUTH_INFO),
                CONF_DEVICES: merged,
            }
        )
        self.hass.config_entries.async_update_entry(entry, data=data)
        if self.source == "reauth":
            return self.async_abort(
                reason="reauth_successful",
                description_placeholders={"title": entry.title},
            )
        return self.async_abort(
            reason="devices_added",
            description_placeholders={
                "title": entry.title,
                "count": str(len(packed)),
            },
        )

    # ------------------------------------------------------------ 重新认证
    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        """登录态失效后重新登录，沿用原条目与手机号."""
        entry_id = self.context.get("entry_id")
        entry = self.hass.config_entries.async_get_entry(entry_id) if entry_id else None
        if entry is not None:
            self._entry = entry
            self._mobile = str(entry.data.get(CONF_MOBILE) or "")
            self._existing_devices = dict(entry.data.get(CONF_DEVICES) or {})
        return await self.async_step_user()

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return TmallGenieOptionsFlow()


class TmallGenieOptionsFlow(OptionsFlow):
    """选项：轮询间隔 / 自动传感器 / 显示名风格 / 增删设备 / 重新登录."""

    def __init__(self) -> None:
        self._devices: dict[str, dict[str, Any]] = {}
        self._client: MtopClient | None = None
        self._sms_sid: str | None = None

    @property
    def _entry(self) -> ConfigEntry:
        return self.config_entry

    @property
    def _mobile(self) -> str:
        return str(self._entry.data.get(CONF_MOBILE) or "")

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="init",
            menu_options=["settings", "devices", "relogin", "authinfo"],
            description_placeholders={"title": self._entry.title},
        )

    # ------------------------------------------------------------ 常规设置
    async def async_step_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        options = self._entry.options
        return self.async_show_form(
            step_id="settings",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_SCAN_INTERVAL,
                        default=int(options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)),
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_SCAN_INTERVAL,
                            max=MAX_SCAN_INTERVAL,
                            step=5,
                            mode=NumberSelectorMode.BOX,
                            unit_of_measurement="秒",
                        )
                    ),
                    vol.Optional(
                        CONF_AUTO_SENSORS,
                        default=bool(options.get(CONF_AUTO_SENSORS, True)),
                    ): BooleanSelector(),
                    vol.Optional(
                        CONF_LABEL_STYLE,
                        default=str(options.get(CONF_LABEL_STYLE, LABEL_STYLE_ALIAS_MODEL)),
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                SelectOptionDict(value=key, label=LABEL_STYLE_NAMES.get(key, key))
                                for key in LABEL_STYLES
                            ],
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    ),
                }
            ),
        )

    # ------------------------------------------------------------ 增删设备
    async def async_step_devices(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        current = {
            dev_id: dict(device)
            for dev_id, device in (self._entry.data.get(CONF_DEVICES) or {}).items()
        }

        # 先把在线设备列表补齐，否则提交时新勾选的设备找不到对应信息
        verify_url = ""
        if not self._devices:
            try:
                await self._async_load_devices()
            except NeedVerify as err:
                errors["base"] = "need_verify"
                verify_url = err.url or ""
                _LOGGER.warning("读取设备列表需要验证：%s", err.url)
            except TmallGenieError as err:
                _LOGGER.warning("读取设备列表失败：%s", err)
                errors["base"] = "cannot_connect"

        if user_input is not None:
            selected = [str(v) for v in (user_input.get(CONF_DEVICES) or [])]
            if not selected:
                errors["base"] = "no_device"
            else:
                packed: dict[str, Any] = {}
                for dev_id in selected:
                    if dev_id in self._devices:
                        packed[dev_id] = _pack_device(self._devices[dev_id])
                    elif dev_id in current:
                        packed[dev_id] = current[dev_id]
                if not packed:
                    errors["base"] = "cannot_connect"
                else:
                    data = dict(self._entry.data)
                    data[CONF_DEVICES] = packed
                    self.hass.config_entries.async_update_entry(self._entry, data=data)
                    return self.async_create_entry(title="", data=self._entry.options)

        if not self._devices:
            # 在线列表拉不到时退回条目里已保存的设备，至少还能删
            self._devices = current

        options = [
            SelectOptionDict(
                value=dev_id,
                label=device_label(device)
                + ("" if device.get("online", True) else "（离线）"),
            )
            for dev_id, device in self._devices.items()
        ]
        return self.async_show_form(
            step_id="devices",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_DEVICES, default=list(current)): SelectSelector(
                        SelectSelectorConfig(
                            options=options,
                            multiple=True,
                            mode=SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
            errors=errors,
            description_placeholders={
                "count": str(len(self._devices)),
                "verify_line": (
                    "\n\n淘宝风控要求验证："
                    f"[▶ 点此在新页面打开淘宝安全验证]({verify_url})"
                    if verify_url
                    else ""
                ),
            },
        )

    def _client_or_new(self) -> MtopClient:
        if self._client is not None:
            return self._client
        self._client = MtopClient(
            async_get_clientsession(self.hass),
            cookies=dict(self._entry.data.get(CONF_COOKIES) or {}),
            utdid=self._entry.data.get(CONF_UTDID),
        )
        self._client.nick = self._entry.data.get(CONF_NICK)
        self._client.mobile = self._mobile
        return self._client

    async def _async_load_devices(self) -> None:
        client = self._client_or_new()
        await client.get_auth_info()
        devices: dict[str, dict[str, Any]] = {}
        for item in await client.list_devices():
            device = normalize_device(item)
            if device["dev_id"]:
                devices[device["dev_id"]] = device
        self._devices = devices

    # ------------------------------------------------------------ 重新登录
    async def async_step_relogin(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"mobile": self._mobile, "code_state": "尚未发送"}
        mobile = self._mobile

        if user_input is not None:
            mobile = str(user_input.get(CONF_MOBILE) or self._mobile).strip()
            code = str(user_input.get(CONF_CODE) or "").strip()
            password = str(user_input.get(CONF_PASSWORD) or "").strip()
            if not _valid_mobile(mobile):
                errors[CONF_MOBILE] = "invalid_mobile"
            else:
                client = self._client_or_new()
                client.mobile = mobile
                try:
                    if not code and not password:
                        data = await client.sms_send(mobile)
                        self._sms_sid = str(data.get("smsSid") or "") or None
                        errors["base"] = "code_sent"
                        placeholders["code_state"] = "验证码已发送"
                    else:
                        if password:
                            await client.password_login(mobile, password)
                        else:
                            await client.sms_login(mobile, code, sms_sid=self._sms_sid)
                        await client.get_auth_info()
                        data = dict(self._entry.data)
                        data.update(
                            {
                                CONF_COOKIES: dict(client.cookies),
                                CONF_NICK: client.nick or data.get(CONF_NICK),
                                CONF_USER_ID: client.user_id or data.get(CONF_USER_ID),
                                CONF_SID: client.sid or data.get(CONF_SID),
                                CONF_AUTH_INFO: client.auth_info or data.get(CONF_AUTH_INFO),
                            }
                        )
                        self.hass.config_entries.async_update_entry(self._entry, data=data)
                        return self.async_create_entry(title="", data=self._entry.options)
                except NeedVerify as err:
                    errors["base"] = "need_verify"
                    placeholders["url"] = err.url or ""
                except NeedAuthInfo:
                    errors["base"] = "need_auth_info"
                except ApiError:
                    errors["base"] = "invalid_auth" if password else "invalid_code"
                except TmallGenieError:
                    errors["base"] = "cannot_connect"

        return self.async_show_form(
            step_id="relogin",
            data_schema=_relogin_schema(mobile),
            errors=errors,
            description_placeholders=placeholders,
        )

    # ------------------------------------------------------------ authInfo 更新
    async def async_step_authinfo(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """账号密码/短信登录被卡时，换个新的 authInfo 续命."""
        errors: dict[str, str] = {}
        if user_input is not None:
            client = self._client_or_new()
            try:
                client.set_auth_info(str(user_input.get(CONF_AUTHINFO_TEXT) or ""))
                await self._async_load_devices()
            except (AuthError, ApiError):
                errors["base"] = "invalid_auth_info"
            except TmallGenieError as err:
                _LOGGER.warning("更新 authInfo 失败：%s", err)
                errors["base"] = "cannot_connect"
            else:
                data = dict(self._entry.data)
                data[CONF_AUTH_INFO] = client.auth_info
                self.hass.config_entries.async_update_entry(self._entry, data=data)
                return self.async_create_entry(title="", data=self._entry.options)

        return self.async_show_form(
            step_id="authinfo",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_AUTHINFO_TEXT): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.TEXT, multiline=True)
                    )
                }
            ),
            errors=errors,
        )

