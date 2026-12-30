"""账号级运行时：登录态、IoT 凭据、设备表、状态轮询."""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    AuthError,
    MtopClient,
    NeedAuthInfo,
    NeedVerify,
    TmallGenieError,
    collect_properties,
    device_label,
    normalize_device,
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
    CONF_TOKEN_EXPIRE,
    CONF_USER_ID,
    CONF_UTDID,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    LABEL_STYLE_ALIAS_MODEL,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .profiles import Profile, build_specs, load_profiles

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
# 每台设备的状态请求之间稍作停顿，避免一次轮询打满
STATUS_GAP = 0.15


class TmallGenieAccount:
    """一个天猫精灵账号（= 一个配置条目）."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.client = MtopClient(
            async_get_clientsession(hass),
            cookies=dict(entry.data.get(CONF_COOKIES) or {}),
            utdid=entry.data.get(CONF_UTDID),
        )
        self.client.nick = entry.data.get(CONF_NICK)
        self.client.user_id = entry.data.get(CONF_USER_ID)
        self.client.sid = entry.data.get(CONF_SID)
        self.client.mobile = entry.data.get(CONF_MOBILE)
        auth_info = entry.data.get(CONF_AUTH_INFO)
        if isinstance(auth_info, dict) and auth_info:
            self.client.auth_info = auth_info
        self._profile_store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.profiles"
        )
        self.product_profiles: dict[str, dict[str, Any]] = {}
        self.profiles: list[Profile] = load_profiles(self._custom_profile_dir)

    # ------------------------------------------------------------ 配置读取
    @property
    def mobile(self) -> str:
        return str(self.entry.data.get(CONF_MOBILE) or "")

    @property
    def nick(self) -> str:
        return str(self.entry.data.get(CONF_NICK) or "")

    @property
    def scan_interval(self) -> int:
        raw = self.entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        try:
            value = int(raw)
        except (TypeError, ValueError):
            value = DEFAULT_SCAN_INTERVAL
        return max(MIN_SCAN_INTERVAL, min(MAX_SCAN_INTERVAL, value))

    @property
    def auto_sensors(self) -> bool:
        return bool(self.entry.options.get(CONF_AUTO_SENSORS, True))

    @property
    def label_style(self) -> str:
        return str(self.entry.options.get(CONF_LABEL_STYLE, LABEL_STYLE_ALIAS_MODEL))

    @property
    def _custom_profile_dir(self):
        return self.hass.config.path("tmall_genie_profiles")

    @property
    def entry_title(self) -> str:
        return f"天猫精灵（{self.mobile}）" if self.mobile else "天猫精灵"

    def devices(self) -> dict[str, dict[str, Any]]:
        """本条目管理的设备（dev_id → 设备信息）."""
        raw = self.entry.data.get(CONF_DEVICES)
        return dict(raw) if isinstance(raw, dict) else {}

    def device_label(self, dev_id: str) -> str:
        device = self.devices().get(dev_id) or {"dev_id": dev_id}
        return device_label(device, self.label_style)

    def specs_for(self, dev_id: str):
        """设备 → 实体清单."""
        device = self.devices().get(dev_id)
        if not device:
            return []
        return build_specs(
            device,
            self.profiles,
            auto_sensors=self.auto_sensors,
            extra_properties=self.product_properties(dev_id),
        )

    def product_properties(self, dev_id: str) -> list[str]:
        """设备档案里声明的属性名（来自 getProductInfo），用于补实体."""
        profile = self.product_profiles.get(dev_id) or {}
        names: list[str] = []
        for key in ("properties", "propertyList", "attributes", "capabilities"):
            value = profile.get(key)
            if isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        name = item.get("identifier") or item.get("name") or item.get("property")
                        if isinstance(name, str) and name:
                            names.append(name)
                    elif isinstance(item, str):
                        names.append(item)
            elif isinstance(value, dict):
                names.extend(str(k) for k in value)
        return names

    # ------------------------------------------------------------ 会话
    async def async_ensure_auth(self) -> None:
        """保证手上有可用的 IoT 凭据."""
        if self.client.auth_info:
            return
        try:
            await self.client.get_auth_info()
        except AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except NeedAuthInfo as err:
            # 网关不给 getAuthInfo：只能让用户在条目 → 配置 → 更新 authInfo 里补
            raise ConfigEntryAuthFailed(str(err)) from err
        except NeedVerify as err:
            raise UpdateFailed(f"需要重新完成淘宝验证：{err.url or ''}") from err
        except TmallGenieError as err:
            raise UpdateFailed(str(err)) from err
        await self._async_persist_session()

    async def _async_persist_session(self) -> None:
        """把最新 Cookie / authInfo 写回配置条目，重启后免登录."""
        data = dict(self.entry.data)
        data[CONF_COOKIES] = dict(self.client.cookies)
        if self.client.auth_info:
            data[CONF_AUTH_INFO] = self.client.auth_info
        if self.client.nick:
            data[CONF_NICK] = self.client.nick
        if self.client.user_id:
            data[CONF_USER_ID] = self.client.user_id
        if self.client.sid:
            data[CONF_SID] = self.client.sid
        if self.client.mobile:
            data[CONF_MOBILE] = self.client.mobile
        if data != dict(self.entry.data):
            self.hass.config_entries.async_update_entry(self.entry, data=data)

    async def async_load_devices(self) -> dict[str, dict[str, Any]]:
        """拉一次「精灵家-全部设备」（配置流程也用这个）."""
        await self.async_ensure_auth()
        raw_devices = await self.client.list_devices()
        devices: dict[str, dict[str, Any]] = {}
        for raw in raw_devices:
            device = normalize_device(raw)
            if device["dev_id"]:
                devices[device["dev_id"]] = device
        return devices

    async def async_load_product_profiles(self, dev_ids: list[str]) -> None:
        """读取设备档案（getProductInfo），失败不影响主流程."""
        await self._async_load_stored_profiles()
        missing = [d for d in dev_ids if d not in self.product_profiles]
        for dev_id in missing:
            device = self.devices().get(dev_id) or {}
            uuid_ = device.get("uuid") or dev_id
            try:
                profile = await self.client.product_info(uuid_, device.get("skill_id"))
            except TmallGenieError as err:
                _LOGGER.debug("读取设备档案失败 %s：%s", dev_id, err)
                continue
            if profile:
                self.product_profiles[dev_id] = profile
        if missing:
            await self._async_store_profiles()

    async def _async_load_stored_profiles(self) -> None:
        if self.product_profiles:
            return
        try:
            stored = await self._profile_store.async_load()
        except (OSError, ValueError):
            stored = None
        if isinstance(stored, dict):
            self.product_profiles = {
                str(k): v for k, v in stored.items() if isinstance(v, dict)
            }

    async def _async_store_profiles(self) -> None:
        try:
            await self._profile_store.async_save(self.product_profiles)
        except (OSError, ValueError) as err:
            _LOGGER.debug("保存设备档案缓存失败：%s", err)


class TmallGenieCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """轮询账号下所有设备的状态."""

    def __init__(self, hass: HomeAssistant, account: TmallGenieAccount) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}-{account.mobile or account.entry.entry_id}",
            update_interval=timedelta(seconds=account.scan_interval),
        )
        self.account = account
        self._fallback_gap = STATUS_GAP
        self.device_meta = account.devices()

    @property
    def client(self) -> MtopClient:
        return self.account.client

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        await self.account.async_ensure_auth()
        dev_ids = list(self.device_meta)
        try:
            statuses = await self.client.list_statuses()
        except NeedVerify as err:
            raise UpdateFailed(f"淘宝风控校验未通过：{err.url or ''}") from err
        except AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except TmallGenieError as err:
            raise UpdateFailed(str(err)) from err

        data: dict[str, dict[str, Any]] = {}
        missing: list[str] = []
        for dev_id, device in self.device_meta.items():
            uuid_ = device.get("uuid") or dev_id
            status = statuses.get(dev_id) or statuses.get(uuid_) or {}
            props = collect_properties(status, device.get("properties"))
            if not status and not device.get("properties"):
                missing.append(dev_id)
            data[dev_id] = props

        # 批量状态接口没覆盖到的设备，逐台补一次（设备多时只补前几台，避免把轮询拖长）
        for dev_id in missing[:10]:
            device = self.device_meta.get(dev_id, {})
            uuid_ = device.get("uuid") or dev_id
            try:
                status = await self.client.get_status(uuid_)
            except AuthError as err:
                raise ConfigEntryAuthFailed(str(err)) from err
            except TmallGenieError as err:
                _LOGGER.debug("读取 %s 状态失败：%s", dev_id, err)
                continue
            data[dev_id] = collect_properties(status, device.get("properties"))
            await asyncio.sleep(self._fallback_gap)
        return data

    # ------------------------------------------------------------ 写状态
    def apply_properties(self, dev_id: str, properties: dict[str, Any]) -> None:
        """控制成功后的乐观更新，避免界面等一个轮询周期."""
        current = dict(self.data or {})
        merged = dict(current.get(dev_id) or {})
        merged.update(properties)
        current[dev_id] = merged
        self.async_set_updated_data(current)

    def properties(self, dev_id: str) -> dict[str, Any]:
        return dict((self.data or {}).get(dev_id) or {})

    def provisions(self) -> dict[str, Any]:
        """给实体 / 诊断用的汇总信息."""
        return {
            "devices": len(self.device_meta),
            "profiles": len(self.account.profiles),
            "product_profiles": len(self.account.product_profiles),
        }
