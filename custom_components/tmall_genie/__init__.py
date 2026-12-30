"""天猫精灵集成入口：条目装载、平台转发、服务注册."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady, HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .api import AuthError, NeedVerify, TmallGenieError
from .const import CONF_DEVICES, DOMAIN, PLATFORMS
from .coordinator import TmallGenieAccount, TmallGenieCoordinator

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

SERVICE_SEND_PROPERTY = "send_property"
SERVICE_REFRESH = "refresh"

ATTR_DEVICE_ID = "device_id"
ATTR_PROPERTIES = "properties"

SERVICE_SEND_PROPERTY_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_DEVICE_ID): cv.string,
        vol.Required(ATTR_PROPERTIES): dict,
    }
)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """注册服务（服务本身与条目无关）."""
    hass.data.setdefault(DOMAIN, {})

    async def _async_send_property(call: ServiceCall) -> None:
        dev_id = call.data[ATTR_DEVICE_ID]
        properties = dict(call.data[ATTR_PROPERTIES])
        for coordinator in list(hass.data[DOMAIN].values()):
            if not isinstance(coordinator, TmallGenieCoordinator):
                continue
            if dev_id not in coordinator.device_meta:
                continue
            try:
                await coordinator.account.client.control(
                    dev_id, properties, skill_id=coordinator.device_meta[dev_id].get("skill_id")
                )
            except TmallGenieError as err:
                raise HomeAssistantError(str(err)) from err
            coordinator.apply_properties(dev_id, properties)
            return
        raise HomeAssistantError(f"没有找到设备 {dev_id}")

    async def _async_refresh(call: ServiceCall) -> None:
        for coordinator in list(hass.data[DOMAIN].values()):
            if isinstance(coordinator, TmallGenieCoordinator):
                await coordinator.async_request_refresh()

    if not hass.services.has_service(DOMAIN, SERVICE_SEND_PROPERTY):
        hass.services.async_register(
            DOMAIN,
            SERVICE_SEND_PROPERTY,
            _async_send_property,
            schema=SERVICE_SEND_PROPERTY_SCHEMA,
        )
    if not hass.services.has_service(DOMAIN, SERVICE_REFRESH):
        hass.services.async_register(DOMAIN, SERVICE_REFRESH, _async_refresh)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """装载一个账号条目."""
    hass.data.setdefault(DOMAIN, {})
    account = TmallGenieAccount(hass, entry)
    if not account.devices():
        raise ConfigEntryNotReady("条目里没有设备，请重新添加")

    await account.async_load_product_profiles(list(account.devices()))
    coordinator = TmallGenieCoordinator(hass, account)
    try:
        await coordinator.async_config_entry_first_refresh()
    except ConfigEntryAuthFailed:
        raise
    except NeedVerify as err:
        raise ConfigEntryNotReady(f"需要完成淘宝验证：{err.url or ''}") from err
    except AuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except TmallGenieError as err:
        raise ConfigEntryNotReady(str(err)) from err

    hass.data[DOMAIN][entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """卸载条目."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unloaded


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """选项变化后重载条目（轮询间隔、自动传感器等）."""
    await hass.config_entries.async_reload(entry.entry_id)


@callback
def async_devices_of(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    """给诊断/服务用的辅助函数."""
    raw = entry.data.get(CONF_DEVICES)
    return dict(raw) if isinstance(raw, dict) else {}
