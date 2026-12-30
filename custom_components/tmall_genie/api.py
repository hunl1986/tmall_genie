"""天猫精灵云端的纯协议客户端（只依赖 aiohttp，不依赖 Home Assistant）.

调用链（与 App 完全一致）：

1. 短信登录
   ``mtop.taobao.mloginService.smsSend`` → ``mtop.taobao.mloginService.smsLogin``
2. 账号密码登录
   ``mtop.taobao.commonuse.mloginService.login``（密码 RSA/PKCS1 加密）
3. 登录成功后拿 IoT token
   ``mtop.alibaba.aicloud.auth.getAuthInfo`` → ``authInfo``（accessToken 等）
4. 设备与状态
   ``iot.getUserDeviceList`` / ``device.getListDeviceBaseInfoWithStatus`` / ``device.getstatus``
5. 控制与档案
   ``iot.deviceControl`` / ``device.getProductInfo``

mtop 签名：``sign = md5(token & t & appKey & data)``，token 取自 Cookie
``_m_h5_tk``（下划线前的部分）；首次请求 token 为空，服务端会回种 Cookie。
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import time
import uuid
from typing import Any
from urllib.parse import unquote

import aiohttp

from .const import (
    API_DEVICE_CONTROL,
    API_DEVICE_DETAIL,
    API_DEVICE_LIST,
    API_DEVICE_LIST_V3,
    API_DEVICE_STATUS,
    API_GET_AUTH_INFO,
    API_LIST_STATUS,
    API_PASSWORD_LOGIN,
    API_PRODUCT_INFO,
    API_SMS_LOGIN,
    API_SMS_SEND,
    APPKEY,
    APP_DEVICE_MODEL,
    APP_OS_VERSION,
    APP_PLATFORM,
    APP_VERSION,
    DEFAULT_NAME,
    H5_GATEWAY,
    JSV,
    LOGIN_RSA_PUBKEY,
    REFERER,
    TTID,
    USER_AGENT,
)

_LOGGER = logging.getLogger(__name__)

# 控制接口的业务错误：这些码不是「参数写错」，而是云端拒绝受理，给出可操作的提示
CONTROL_BLOCKED_CODES: dict[str, str] = {
    "501303": (
        "天猫精灵云端拒绝受理该控制（501303 阿里云业务处理失败）："
        "App 端会带 SecurityGuard 的 ecode 签名，H5 通道没有，"
        "这类型号目前只能在天猫精灵 App 里控制"
    ),
    "300003": "控制参数不被云端接受（300003 接口参数错误），请检查动作名与属性名",
    "FAIL_BIZ_AUTH_ACCESS_ILLEGAL": "登录会话已失效，请在集成里重新登录淘宝账号",
}

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30)
# mtop 令牌失效类错误码，命中后重新请求一次（服务端会重新下发 Cookie）
TOKEN_RETRY_CODES = ("FAIL_SYS_TOKEN_EMPTY", "FAIL_SYS_TOKEN_EXOIRED", "FAIL_SYS_TOKEN_EXPIRED")
# 风控类错误码：需要用户完成验证
VERIFY_CODES = ("RGV587_ERROR", "FAIL_SYS_USER_VALIDATE", "FAIL_SYS_ILLEGAL_ACCESS")
# authInfo 里代表「这是一份可用凭据」的字段（至少命中一个才认为粘贴正确）
_AUTH_INFO_TOKEN_KEYS = (
    "accessToken",
    "access_token",
    "refreshToken",
    "refresh_token",
    "token",
    "skillToken",
    "expireTime",
    "expiresIn",
)


class TmallGenieError(Exception):
    """集成内所有异常的基类."""

    def __init__(self, message: str, *, ret: str | None = None, api: str | None = None) -> None:
        super().__init__(message)
        self.ret = ret
        self.api = api


class AuthError(TmallGenieError):
    """登录态失效，需要重新登录."""


class NeedVerify(TmallGenieError):
    """触发淘宝风控，需要用户完成滑块/验证码.

    ``denied=True`` 表示服务端给的是「直接拒绝」页面（punish 模板带
    ``pureDenyWait=true`` / ``action=wait``）：这种页面没有滑块可解，
    只能等冷却、换网络/设备指纹，或者改用 Cookie 导入登录态。
    """

    def __init__(
        self,
        message: str,
        url: str | None = None,
        *,
        ret: str | None = None,
        denied: bool = False,
    ) -> None:
        super().__init__(message, ret=ret)
        self.url = url
        self.denied = denied


class NeedAuthInfo(TmallGenieError):
    """H5 入口没有开放 getAuthInfo，需要用户手动提供 App 抓到的 authInfo.

    ``mtop.alibaba.aicloud.auth.getAuthInfo`` 只在 App 网关（acs + SecurityGuard）
    下可用，H5 网关固定返回 ``FAIL_SYS_UNAUTHORIZED_ENTRANCE``。拿到一次 authInfo
    后，其余 IoT 接口（设备列表 / 状态 / 控制）在 H5 都是通的。
    """

    def __init__(self, message: str = "", *, ret: str | None = None) -> None:
        super().__init__(
            message or "当前网关不支持获取 authInfo，需要手动粘贴一次 authInfo", ret=ret
        )


class ApiError(TmallGenieError):
    """接口返回非 SUCCESS."""


# ---------------------------------------------------------------- 基础工具
_OWN_UTDID_RE = re.compile(r"A[0-9a-f]{23}")


def gen_utdid(seed: str | None = None) -> str:
    """生成 mtop 设备标识（App 用 SecurityGuard 的 utdid）.

    服务端只把它当作设备指纹，格式为 24 位左右的大小写字母数字混合串。
    集成自产的指纹固定是 ``A`` + 23 位小写十六进制，便于和浏览器 ``cna`` 区分。
    """
    if seed:
        digest = hashlib.md5(seed.encode()).hexdigest()
        return "A" + digest[:23]
    return "A" + uuid.uuid4().hex[:23]


def is_own_utdid(value: str | None) -> bool:
    """判断是不是集成自己生成的设备指纹（而不是被浏览器 cna 污染过的值）."""
    return bool(value) and _OWN_UTDID_RE.fullmatch(value or "") is not None


def mtop_sign(token: str, timestamp: str, appkey: str, data: str) -> str:
    """mtop h5 签名."""
    raw = f"{token}&{timestamp}&{appkey}&{data}"
    return hashlib.md5(raw.encode()).hexdigest()


def _der_tlv(blob: bytes, pos: int) -> tuple[int, int, bytes]:
    """读取一个 DER TLV，返回 (tag, 下一个位置, 内容)."""
    tag = blob[pos]
    pos += 1
    length = blob[pos]
    pos += 1
    if length & 0x80:
        count = length & 0x7F
        length = int.from_bytes(blob[pos : pos + count], "big")
        pos += count
    content = blob[pos : pos + length]
    return tag, pos + length, content


def _rsa_public_numbers(pubkey_b64: str) -> tuple[int, int]:
    """从 X.509 SubjectPublicKeyInfo 里取出 (n, e).

    只解析 RSA 公钥必需的几层结构，避免引入 cryptography 依赖。
    """
    der = base64.b64decode(pubkey_b64)
    _, pos, spki = _der_tlv(der, 0)  # SubjectPublicKeyInfo
    _, pos, _algo = _der_tlv(spki, 0)  # AlgorithmIdentifier
    _, _, bitstring = _der_tlv(spki, pos)  # BIT STRING
    inner = bitstring[1:]  # 去掉 unused-bits 字节
    # RSAPublicKey ::= SEQUENCE { modulus INTEGER, publicExponent INTEGER }
    _, pos, seq = _der_tlv(inner, 0)
    _, pos, mod = _der_tlv(seq, 0)
    _, _, exp = _der_tlv(seq, pos)
    return int.from_bytes(mod, "big"), int.from_bytes(exp, "big")


def _pkcs1_pad(message: bytes, key_len: int) -> bytes:
    """PKCS#1 v1.5 类型 2 填充."""
    if len(message) > key_len - 11:
        raise TmallGenieError("密码过长，无法用 RSA 加密")
    pad_len = key_len - len(message) - 3
    padding = bytearray()
    while len(padding) < pad_len:
        padding.extend(uuid.uuid4().bytes)
    padding = bytes(b for b in padding if b != 0)[:pad_len]
    while len(padding) < pad_len:  # 极端情况下补非零字节
        padding += b"\x01"
    return b"\x00\x02" + padding + b"\x00" + message


def rsa_encrypt_password(password: str) -> str:
    """按 App 的做法加密密码：RSA/ECB/PKCS1Padding + Base64."""
    n, e = _rsa_public_numbers(LOGIN_RSA_PUBKEY)
    key_len = (n.bit_length() + 7) // 8
    padded = _pkcs1_pad(password.encode(), key_len)
    cipher = pow(int.from_bytes(padded, "big"), e, n)
    return base64.b64encode(cipher.to_bytes(key_len, "big")).decode()


def parse_cookie_string(raw: str) -> dict[str, str]:
    """把浏览器/抓包得到的 Cookie 头转成字典."""
    cookies: dict[str, str] = {}
    for item in (raw or "").replace("\n", ";").split(";"):
        item = item.strip()
        if not item or "=" not in item:
            continue
        name, value = item.split("=", 1)
        name = name.strip()
        if name:
            cookies[name] = value.strip()
    return cookies


def cookie_to_string(cookies: dict[str, str]) -> str:
    """把 Cookie 字典还原成 Cookie 头，便于用户备份."""
    return "; ".join(f"{k}={v}" for k, v in cookies.items())


def _ret_code(payload: dict[str, Any]) -> str:
    ret = payload.get("ret") or []
    if isinstance(ret, str):
        return ret
    return ret[0] if ret else ""


def _ret_ok(code: str) -> bool:
    return code.startswith("SUCCESS")


def _is_pure_deny(url: str) -> bool:
    """判断 punish 页面是不是「直接拒绝」型（没有滑块/验证码可解）."""
    if not url:
        return False
    lowered = url.lower()
    return "puredenywait=true" in lowered or "action=wait" in lowered


# ---------------------------------------------------------------- 客户端
class MtopClient:
    """一个天猫精灵账号对应一个客户端实例."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        *,
        cookies: dict[str, str] | None = None,
        utdid: str | None = None,
        appkey: str = APPKEY,
    ) -> None:
        self._session = session
        cookies = dict(cookies or {})
        # 老版本曾把浏览器 cna 当 utdid 存进条目；这种值一律不再沿用（会「拒绝服务」），
        # 用它的 md5 派生出稳定的集成自有指纹，重启后不变，也不需要改条目数据
        if utdid and not is_own_utdid(utdid):
            _LOGGER.debug("条目里的设备指纹不是集成自产格式（%s），改为稳定派生值", utdid)
            utdid = gen_utdid(seed=utdid)
        self.utdid = utdid or gen_utdid()
        self.cookies = {
            name: value
            for name, value in cookies.items()
            if (name or "").strip().lower() != "cna" and value
        }
        self.appkey = appkey
        # 最近一次手机号登录使用的号码，写回配置条目用
        self.mobile: str | None = None
        self.nick: str | None = None
        self.user_id: str | None = None
        self.sid: str | None = None
        self.auth_info: dict[str, Any] | None = None

    # ------------------------------------------------------------ 令牌
    @property
    def token(self) -> str:
        raw = self.cookies.get("_m_h5_tk", "")
        return raw.split("_")[0] if raw else ""

    def _merge_cookies(self, resp: aiohttp.ClientResponse) -> None:
        for name, morsel in resp.cookies.items():
            self.cookies[name] = morsel.value
        # 某些响应会通过 Set-Cookie 下发多条 _m_h5_tk（x5 场景），保留最新值
        for raw in resp.headers.getall("Set-Cookie", []):
            head = raw.split(";", 1)[0]
            if "=" in head:
                name, value = head.split("=", 1)
                name = name.strip()
                if name.startswith("_m_h5_tk") or name in (
                    "cookie2",
                    "x5sec",
                    "_tb_token_",
                    "sgcookie",
                    "unb",
                    "_l_g_",
                ):
                    self.cookies[name] = value.strip()

    def update_cookies(self, cookies: dict[str, str]) -> None:
        """并入浏览器那套「会话票据」，但**设备指纹保持集成自己那一套不变**.

        实测结论（v1.4.2 回滚）：把发请求的设备指纹（utdid）换成浏览器的 ``cna``
        之后，服务端持续返回「拒绝服务」。风控放行票只要求「请求仍来自一个稳定设备」，
        并不要求沿用浏览器的设备号。所以这里**只取票据和签名 token**
        （``x5sec`` / ``_m_h5_tk`` / ``_m_h5_tk_enc`` / ``sgcookie`` / ``unb`` / ``cookie2`` …），
        ``cna`` 一律丢弃，``self.utdid`` 永不改动。
        """
        for name, value in (cookies or {}).items():
            name = (name or "").strip()
            if not name or value is None or not str(value).strip():
                continue
            if name.lower() == "cna":
                # 浏览器设备号：带进请求就等于把设备指纹换成浏览器，直接丢掉
                continue
            self.cookies[name] = str(value).strip()

    @property
    def has_verify_pass(self) -> bool:
        """是否已带上风控放行票（x5sec / 验证后种下的 sgcookie）."""
        return bool(self.cookies.get("x5sec"))

    def _headers(self) -> dict[str, str]:
        return {
            "User-Agent": USER_AGENT,
            "Referer": REFERER,
            "Origin": "https://h5.m.taobao.com",
            "Accept": "application/json",
            "x-requested-with": "XMLHttpRequest",
        }

    async def call(
        self,
        api: str,
        data: dict[str, Any] | None = None,
        *,
        version: str = "1.0",
        need_session: bool = False,
    ) -> dict[str, Any]:
        """调用一个 mtop 接口，返回原始 JSON（ret 为 SUCCESS 时）."""
        payload = json.dumps(data or {}, separators=(",", ":"), ensure_ascii=False)
        last: dict[str, Any] = {}
        for attempt in range(3):
            timestamp = str(int(time.time() * 1000))
            params = {
                "jsv": JSV,
                "appKey": self.appkey,
                "t": timestamp,
                "sign": mtop_sign(self.token, timestamp, self.appkey, payload),
                "api": api,
                "v": version,
                "type": "originaljson",
                "dataType": "json",
                "H5Request": "true",
                "data": payload,
            }
            url = H5_GATEWAY.format(api=api, version=version)
            try:
                async with self._session.get(
                    url, params=params, headers=self._headers(), cookies=self.cookies, timeout=REQUEST_TIMEOUT
                ) as resp:
                    self._merge_cookies(resp)
                    body = await resp.text()
            except aiohttp.ClientError as err:
                raise TmallGenieError(f"网络请求失败：{err}", api=api) from err
            except TimeoutError as err:
                raise TmallGenieError("请求超时，请检查网络", api=api) from err

            try:
                result = json.loads(body)
            except ValueError as err:
                raise TmallGenieError(f"接口返回非 JSON：{body[:120]}", api=api) from err

            last = result
            code = _ret_code(result)
            if _ret_ok(code):
                _LOGGER.debug("mtop %s -> %s", api, code)
                return result

            token_problem = any(c in code for c in TOKEN_RETRY_CODES)
            if token_problem and attempt < 2:
                _LOGGER.debug("mtop %s 令牌失效(%s)，重试第 %s 次", api, code, attempt + 1)
                continue

            if "FAIL_SYS_SESSION_EXPIRED" in code:
                raise AuthError("登录状态已过期，请重新登录", ret=code, api=api)
            if any(c in code for c in VERIFY_CODES):
                punish_url = ""
                data_field = result.get("data")
                if isinstance(data_field, dict):
                    punish_url = data_field.get("url") or ""
                denied = _is_pure_deny(punish_url)
                raise NeedVerify(
                    "淘宝直接拒绝了这次登录（无滑块可解），需要等冷却或改用 Cookie 导入"
                    if denied
                    else "触发淘宝风控校验，需要先在浏览器完成验证",
                    punish_url or None,
                    ret=code,
                    denied=denied,
                )
            raise ApiError(f"{api} 调用失败：{code}", ret=code, api=api)

        raise ApiError(f"{api} 调用失败：{_ret_code(last)}", ret=_ret_code(last), api=api)

    # ------------------------------------------------------------ 登录
    def _base_login_info(self) -> dict[str, Any]:
        return {
            "appName": self.appkey,
            "appVersion": APP_VERSION,
            "deviceId": self.utdid,
            "utdid": self.utdid,
            "ttid": TTID,
            "site": 0,
            "locale": "zh_CN",
            "sdkVersion": "1.0.0",
        }

    def _ext(self, trace_id: str | None = None) -> str:
        return json.dumps(
            {
                "apiVersion": "2.0",
                "deviceName": "HomeAssistant",
                "sdkTraceId": trace_id or uuid.uuid4().hex,
            },
            separators=(",", ":"),
        )

    def _login_payload(self, login_info: dict[str, Any], trace_id: str | None = None) -> dict[str, Any]:
        info = self._base_login_info()
        info.update(login_info)
        return {
            "ext": self._ext(trace_id),
            "loginInfo": json.dumps(info, separators=(",", ":"), ensure_ascii=False),
            "riskControlInfo": "{}",
        }

    async def sms_send(self, mobile: str, *, country_code: str = "86") -> dict[str, Any]:
        """下发短信验证码，返回 data（含 smsSid / codeLength 等）."""
        payload = self._login_payload(
            {"loginId": mobile, "countryCode": country_code, "phoneCode": country_code}
        )
        result = await self.call(API_SMS_SEND, payload)
        self.mobile = mobile
        data = result.get("data")
        return data if isinstance(data, dict) else {}

    async def sms_login(
        self,
        mobile: str,
        code: str,
        *,
        sms_sid: str | None = None,
        country_code: str = "86",
    ) -> dict[str, Any]:
        """短信验证码登录，成功后 Cookie 已写入客户端."""
        login_info = {
            "loginId": mobile,
            "countryCode": country_code,
            "phoneCode": country_code,
            "smsCode": code,
        }
        if sms_sid:
            login_info["smsSid"] = sms_sid
        result = await self.call(API_SMS_LOGIN, self._login_payload(login_info))
        return self._apply_login_result(result, mobile)

    async def password_login(self, account: str, password: str) -> dict[str, Any]:
        """账号密码登录（密码按 App 的做法 RSA 加密）."""
        payload = self._login_payload(
            {
                "loginId": account,
                "password": rsa_encrypt_password(password),
                "pwdEncrypted": True,
                "loginType": "1",
            }
        )
        result = await self.call(API_PASSWORD_LOGIN, payload)
        return self._apply_login_result(result, account)

    def _apply_login_result(self, result: dict[str, Any], account: str) -> dict[str, Any]:
        data = result.get("data")
        data = data if isinstance(data, dict) else {}
        self.nick = data.get("nick") or self.nick
        self.user_id = str(data.get("userId") or "") or None
        self.sid = data.get("sid") or self.sid
        # App 会把返回里的 cookies 数组并入 CookieJar
        for raw in data.get("cookies") or []:
            if isinstance(raw, str) and "=" in raw:
                name, value = raw.split("=", 1)
                self.cookies[name.strip()] = value.strip()
        if account.isdigit() and len(account) == 11:
            self.mobile = account
        elif not self.mobile:
            self.mobile = str(data.get("loginPhone") or "") or None
        _LOGGER.debug("登录成功 nick=%s userId=%s", self.nick, self.user_id)
        return data

    async def check_login(self) -> dict[str, Any]:
        """用 getAuthInfo 验证当前 Cookie 是否还有效，并取回 authInfo."""
        return await self.get_auth_info()

    # ------------------------------------------------------------ IoT
    async def get_auth_info(self) -> dict[str, Any]:
        """获取 IoT 侧访问凭据（App 里的 authInfo）.

        已经手动提供过 authInfo 时直接复用，不再请求网关。
        """
        if isinstance(self.auth_info, dict) and self.auth_info:
            return self.auth_info
        data = {
            "tbId": self.nick or "",
            "nick": self.nick or "",
            "utdId": self.utdid,
            "bizType": "AILABS",
            "appType": "ANDROID",
        }
        try:
            result = await self.call(API_GET_AUTH_INFO, data, need_session=True)
        except ApiError as err:
            code = err.ret or ""
            if "UNAUTHORIZED_ENTRANCE" in code or "API访问入口未授权" in code:
                raise NeedAuthInfo(ret=code) from err
            raise
        body = result.get("data")
        model = body.get("model") if isinstance(body, dict) else None
        if not isinstance(model, dict):
            raise AuthError("获取 IoT 凭据失败（authInfo 为空）")
        self.auth_info = model
        if model.get("userId") and not self.user_id:
            self.user_id = str(model["userId"])
        return model

    def set_auth_info(self, raw: Any) -> dict[str, Any]:
        """解析用户粘贴的 authInfo（App 抓包得到的 data.model 或整个响应）."""
        data: Any = raw
        if isinstance(raw, str):
            text = raw.strip()
            if not text:
                raise AuthError("authInfo 为空")
            if text.startswith("data="):  # 从表单/日志里直接抠出来的
                text = unquote(text[5:])
            try:
                data = json.loads(text)
            except ValueError as err:
                raise AuthError("authInfo 不是合法 JSON") from err

        if isinstance(data, dict) and "data" in data and isinstance(data["data"], dict):
            data = data["data"]
        if isinstance(data, dict) and "model" in data and isinstance(data["model"], dict):
            data = data["model"]
        if not isinstance(data, dict) or not data:
            raise AuthError("authInfo 结构不对：需要包含 accessToken 等字段的 JSON 对象")
        if not any(key in data for key in _AUTH_INFO_TOKEN_KEYS):
            raise AuthError("authInfo 里没有 accessToken / refreshToken，抓的不是这个接口")

        self.auth_info = data
        if data.get("userId") and not self.user_id:
            self.user_id = str(data["userId"])
        return data

    def auth_info_string(self) -> str:
        """authInfo 在各接口里以 JSON 字符串形式传递."""
        if not self.auth_info:
            raise AuthError("尚未获取 IoT 凭据")
        return json.dumps(self.auth_info, separators=(",", ":"), ensure_ascii=False)

    def app_info_string(self) -> str:
        """App 随请求上报的客户端信息（对应 AppInfoUtils.getAppInfo 的产物）."""
        return json.dumps(
            {
                "appName": DEFAULT_NAME,
                "appVersion": APP_VERSION,
                "platform": APP_PLATFORM,
                "deviceModel": APP_DEVICE_MODEL,
                "osVersion": APP_OS_VERSION,
            },
            separators=(",", ":"),
            ensure_ascii=False,
        )

    async def list_devices(self) -> list[dict[str, Any]]:
        """「精灵家-全部设备」列表.

        优先走 App 现役的 ``getAllDevicesV3``（必须带 ``appInfo`` 与
        ``params="{}"``，缺 ``params`` 会被判 FAIL_SYS_BIZPARAM_MISSED）；
        老接口 ``getUserDeviceList`` 已对普通登录态失效，仅留作兜底。
        """
        devices: list[dict[str, Any]] = []
        errors: list[Exception] = []
        try:
            result = await self.call(
                API_DEVICE_LIST_V3,
                {
                    "authInfo": self.auth_info_string(),
                    "appInfo": self.app_info_string(),
                    "params": "{}",
                },
                need_session=True,
            )
            devices = _extract_devices(result)
        except (TmallGenieError, AuthError) as err:
            errors.append(err)
        if devices:
            return devices

        try:
            result = await self.call(
                API_DEVICE_LIST, {"authInfo": self.auth_info_string()}, need_session=True
            )
            devices = _extract_devices(result)
        except (TmallGenieError, AuthError) as err:
            errors.append(err)
        if devices:
            return devices
        if errors:
            raise errors[0]
        return []

    async def list_statuses(self) -> dict[str, dict[str, Any]]:
        """一次取回所有设备状态；失败时返回空字典（由上层降级处理）."""
        try:
            result = await self.call(
                API_LIST_STATUS, {"authInfo": self.auth_info_string()}, need_session=True
            )
        except TmallGenieError as err:
            _LOGGER.debug("批量状态接口不可用：%s", err)
            return {}
        body = result.get("data")
        model = body.get("model") if isinstance(body, dict) else None
        if not isinstance(model, dict):
            return {}
        statuses: dict[str, dict[str, Any]] = {}
        for key, value in model.items():
            if isinstance(value, dict):
                statuses[str(key)] = value
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        dev_id = item.get("devId") or item.get("uuid") or item.get("iotId")
                        if dev_id:
                            statuses[str(dev_id)] = item
        return statuses

    async def get_status(self, uuid_: str) -> dict[str, Any]:
        """单台设备状态."""
        result = await self.call(
            API_DEVICE_STATUS,
            {"authInfo": self.auth_info_string(), "uuid": uuid_},
            need_session=True,
        )
        body = result.get("data")
        if isinstance(body, dict):
            model = body.get("model")
            if isinstance(model, dict):
                return model
            return body
        return {}

    async def control(
        self,
        dev_id: str,
        params: dict[str, Any],
        *,
        skill_id: str | int | None = None,
    ) -> dict[str, Any]:
        """下发属性控制.

        ``params`` 的真实结构是 ``{"action","attribute","value"}``（H5 面板同款），
        例如 ``{"action":"TurnOn","attribute":"powerstate","value":"on"}``；
        也兼容 ``{"powerstate":"on"}`` 这种直给属性的写法。
        """
        if not isinstance(params, dict) or not params:
            raise TmallGenieError("控制参数不能为空")
        result = await self.call(
            API_DEVICE_CONTROL,
            {
                "authInfo": self.auth_info_string(),
                "devId": dev_id,
                "params": json.dumps(params, separators=(",", ":"), ensure_ascii=False),
                "skillId": "" if skill_id is None else str(skill_id),
            },
            need_session=True,
        )
        body = result.get("data")
        body = body if isinstance(body, dict) else {}
        code = str(body.get("msgCode") or "")
        if code in CONTROL_BLOCKED_CODES:
            raise TmallGenieError(CONTROL_BLOCKED_CODES[code])
        return body

    async def device_detail(self, dev_id: str, skill_id: Any | None = None) -> dict[str, Any]:
        """设备档案（App 的 ``iot.getDeviceDetail``）.

        返回里 ``properties`` 是该设备的动作能力清单（如 ``TurnOn`` /
        ``SetTemperature`` / ``SetWindSpeed``），``status`` 是当前状态，
        正是「按 App 功能生成品类专属实体」所需的一手依据。
        """
        payload: dict[str, Any] = {
            "authInfo": self.auth_info_string(),
            "devId": dev_id,
        }
        if skill_id not in (None, ""):
            payload["skillId"] = str(skill_id)
        result = await self.call(API_DEVICE_DETAIL, payload, need_session=True)
        body = result.get("data")
        if isinstance(body, dict):
            model = body.get("model")
            if isinstance(model, dict):
                return model
            return body
        return {}

    async def product_info(self, uuid_: str, skill_id: Any | None = None) -> dict[str, Any]:
        """设备档案（产品能力信息），返回原始 JSON.

        先走 ``getDeviceDetail``（实测可用），失败再退回 ``getProductInfo``。
        """
        try:
            detail = await self.device_detail(uuid_, skill_id)
        except (TmallGenieError, AuthError) as err:
            _LOGGER.debug("getDeviceDetail 失败，退回 getProductInfo：%s", err)
            detail = {}
        if detail:
            return detail
        result = await self.call(
            API_PRODUCT_INFO,
            {"authInfo": self.auth_info_string(), "uuid": uuid_},
            need_session=True,
        )
        body = result.get("data")
        if isinstance(body, dict):
            model = body.get("model")
            if isinstance(model, dict):
                return model
            return body
        return {}


# ---------------------------------------------------------------- 数据解析
def _extract_devices(result: dict[str, Any]) -> list[dict[str, Any]]:
    """从设备列表响应里取出设备数组（兼容 data/model 多层包装）."""
    body = result.get("data")
    if not isinstance(body, dict):
        return []
    model = body.get("model", body)
    if isinstance(model, dict):
        model = model.get("devices") or model.get("models") or model.get("deviceList") or []
    if not isinstance(model, list):
        return []
    return [d for d in model if isinstance(d, dict)]

def as_bool(value: Any) -> bool | None:
    """把天猫精灵各种在线/开关写法统一成 bool."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("1", "on", "true", "online", "open", "yes"):
            return True
        if text in ("0", "off", "false", "offline", "close", "no", ""):
            return False
    return None


def is_online(device: dict[str, Any], status: dict[str, Any] | None = None) -> bool:
    """判断设备是否在线（离线设备实体置灰）."""
    for source in (status or {}, device):
        for key in ("onlinestate", "onlineState", "status", "deviceStatus", "online"):
            if key in source:
                value = source[key]
                if isinstance(value, dict):
                    for sub in ("onlinestate", "status", "desc"):
                        if sub in value:
                            parsed = as_bool(value[sub])
                            if parsed is not None:
                                return parsed
                    continue
                parsed = as_bool(value)
                if parsed is not None:
                    return parsed
    return True


# 设备对象里的元信息字段：不是设备属性，不能当成状态/传感器
DEVICE_META_KEYS = {
    "devId",
    "uuid",
    "iotId",
    "alias",
    "devName",
    "deviceName",
    "devType",
    "devTypeEn",
    "devtype",
    "productKey",
    "brand",
    "icon",
    "mac",
    "skillId",
    "model",
    "particularModel",
    "isAppControlable",
    "networkType",
    "source",
    "cookie",
    "jumpUrl",
    "parentDeviceId",
    "children",
    "extensions",
    "feature",
    "platform",
    "typeGroup",
    "zone",
    "area",
    "id",
    "name",
    "tag",
    "roomName",
    "deviceToken",
}


def collect_properties(*sources: Any) -> dict[str, Any]:
    """把设备 / 状态响应里各层属性合并成扁平字典.

    天猫精灵不同接口把属性放在 ``properties`` / ``property`` / ``data`` /
    ``status`` 下，个别品类还会直接平铺，这里按优先级合并，后出现的覆盖先出现的。
    """
    merged: dict[str, Any] = {}
    for source in sources:
        if not isinstance(source, dict):
            continue
        for key in ("properties", "property", "props", "attributes"):
            value = source.get(key)
            if isinstance(value, str):
                try:
                    value = json.loads(value)
                except ValueError:
                    value = None
            if isinstance(value, dict):
                merged.update(value)
        for key in ("data", "status", "state", "deviceStatus"):
            value = source.get(key)
            if isinstance(value, str):
                try:
                    value = json.loads(value)
                except ValueError:
                    value = None
            if isinstance(value, dict) and not any(
                k in value for k in ("desc", "icon")
            ):
                merged.update({k: v for k, v in value.items() if not isinstance(v, (dict, list))})
        # 平铺的标量属性（元信息字段不算属性）
        for key, value in source.items():
            if isinstance(value, (str, int, float, bool)) and key not in merged:
                if key in DEVICE_META_KEYS:
                    continue
                merged[key] = value
    return merged


def normalize_device(raw: dict[str, Any]) -> dict[str, Any]:
    """把 App 的设备对象整理成集成内部结构."""
    dev_id = str(raw.get("devId") or raw.get("uuid") or raw.get("iotId") or "")
    props = collect_properties(raw)
    return {
        "dev_id": dev_id,
        "uuid": str(raw.get("uuid") or dev_id),
        "alias": (raw.get("alias") or "").strip(),
        "dev_name": (raw.get("devName") or raw.get("deviceName") or "").strip(),
        "dev_type": str(raw.get("devType") or "").strip(),
        "dev_type_en": str(raw.get("devTypeEn") or raw.get("devtype") or "").strip(),
        "product_key": str(raw.get("productKey") or "").strip(),
        "model": _stringify(raw.get("model") or raw.get("particularModel") or ""),
        "brand": _stringify(raw.get("brand") or ""),
        "icon": str(raw.get("icon") or ""),
        "skill_id": raw.get("skillId"),
        "is_controllable": bool(raw.get("isAppControlable", True)),
        "mac": str(raw.get("mac") or ""),
        "platform": _stringify((raw.get("platform") or {}).get("name") if isinstance(raw.get("platform"), dict) else raw.get("platform") or ""),
        "online": is_online(raw),
        "properties": props,
        "feature": raw.get("feature"),
        "raw": raw,
    }


def _stringify(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        for key in ("name", "model", "value", "text"):
            if isinstance(value.get(key), str):
                return value[key].strip()
        return ""
    if value is None:
        return ""
    return str(value)


def device_label(device: dict[str, Any], style: str = "alias_model") -> str:
    """设备显示名：别名（型号）.

    * ``alias_model``：``客厅灯（球泡灯）``，缺一项时退化为另一项；
    * ``alias``：只用别名；
    * ``model``：只用型号。
    """
    alias = device.get("alias") or ""
    model = device.get("dev_name") or device.get("model") or device.get("dev_type") or ""
    if style == "alias":
        return alias or model or device.get("dev_id", "")
    if style == "model":
        return model or alias or device.get("dev_id", "")
    if alias and model and alias != model:
        return f"{alias}（{model}）"
    return alias or model or device.get("dev_id", "")
