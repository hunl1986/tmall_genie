"""实体基类：属性读取、写属性、可用性、设备注册信息."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import TmallGenieError, as_bool, device_label
from .const import (
    DOMAIN,
    POWER_OFF_VALUES,
    POWER_ON_VALUES,
    POWER_CMD_OFF,
    POWER_CMD_ON,
)
from .coordinator import TmallGenieCoordinator
from .profiles import EntitySpec, property_label

_LOGGER = logging.getLogger(__name__)

REFRESH_DELAY = 2.0


def power_is_on(value: Any, mapping: dict[str, Any] | None = None) -> bool | None:
    """把属性值翻译成开关状态；``mapping`` 是档案里自定义的 on/off 取值."""
    if mapping:
        on_values = [str(v).lower() for v in mapping.get("on") or POWER_ON_VALUES]
        off_values = [str(v).lower() for v in mapping.get("off") or POWER_OFF_VALUES]
        text = str(value).strip().lower()
        if text in on_values:
            return True
        if text in off_values:
            return False
        return None
    return as_bool(value)


def power_command(on: bool, mapping: dict[str, Any] | None = None) -> str:
    """开关指令值：档案没写就用天猫精灵统一的 on / off."""
    if mapping:
        key = "cmd_on" if on else "cmd_off"
        if isinstance(mapping.get(key), str):
            return mapping[key]
        values = mapping.get("on" if on else "off") or []
        if values:
            return str(values[0])
    return POWER_CMD_ON if on else POWER_CMD_OFF


def match_option(value: Any, options: dict[str, list[str]] | None) -> str | None:
    """把设备返回的模式值映射成 HA 选项键."""
    if not options:
        return None
    if value is None:
        return None
    text = str(value).strip().lower()
    for key, aliases in options.items():
        if text == str(key).lower():
            return key
        for alias in aliases or []:
            if text == str(alias).strip().lower():
                return key
    return None


def option_command(key: str, options: dict[str, list[str]] | None) -> Any:
    """HA 选项键 → 设备取值（取别名列表第一个，没有别名就用键本身）."""
    if not options:
        return key
    aliases = options.get(key) or []
    if aliases:
        return aliases[0]
    return key


def coerce_number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def coerce_int(value: Any) -> int | None:
    number = coerce_number(value)
    if number is None:
        return None
    return int(round(number))


class TmallGenieEntity(CoordinatorEntity[TmallGenieCoordinator], Entity):
    """天猫精灵设备实体的公共部分."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        coordinator: TmallGenieCoordinator,
        dev_id: str,
        spec: EntitySpec,
    ) -> None:
        super().__init__(coordinator)
        self.spec = spec
        self.dev_id = dev_id
        self.account = coordinator.account
        self.device = coordinator.device_meta.get(dev_id, {})
        self._attr_unique_id = f"{dev_id}_{spec.uid_suffix}"
        self._attr_name = spec.name
        self._attr_entity_registry_enabled_default = True

    # ------------------------------------------------------------ 基础信息
    @property
    def device_info(self) -> DeviceInfo:
        device = self.device
        model = device.get("dev_name") or device.get("model") or device.get("dev_type") or ""
        info: DeviceInfo = {
            "identifiers": {(DOMAIN, self.dev_id)},
            "name": device_label(device, self.account.label_style),
            "manufacturer": device.get("brand") or "天猫精灵",
            "model": model or None,
            "model_id": device.get("product_key") or None,
            "sw_version": device.get("sw_version") or None,
            "serial_number": device.get("mac") or None,
        }
        product_key = device.get("product_key")
        if product_key:
            info["hw_version"] = product_key
        area = device.get("area") or device.get("zone")
        if isinstance(area, str) and area:
            info["suggested_area"] = area
        return {k: v for k, v in info.items() if v is not None}

    @property
    def available(self) -> bool:
        """设备离线时置灰（避免用户以为指令已生效）."""
        if not super().available:
            return False
        props = self.props
        parsed = as_bool(props.get("onlinestate", props.get("onlineState")))
        if parsed is not None:
            return parsed
        return bool(self.device.get("online", True))

    # ------------------------------------------------------------ 属性
    @property
    def props(self) -> dict[str, Any]:
        return self.coordinator.properties(self.dev_id)

    def prop(self, name: str, default: Any = None) -> Any:
        value = self.props.get(name)
        return default if value is None or value == "" else value

    def mapping(self, key: str) -> dict[str, Any]:
        value = self.spec.get(key)
        return value if isinstance(value, dict) else {}

    def attr_name(self, name: str) -> str:
        return property_label(name)

    # ------------------------------------------------------------ 写属性
    async def async_set_properties(self, values: dict[str, Any]) -> None:
        """下发属性并做乐观更新；失败时抛出 HomeAssistantError 由平台包装."""
        if not values:
            return
        if not self.available:
            raise TmallGenieError("设备离线，无法下发指令")
        skill_id = self.device.get("skill_id")
        await self.account.client.control(self.dev_id, values, skill_id=skill_id)
        self.coordinator.apply_properties(self.dev_id, values)
        self._schedule_refresh()

    @callback
    def _schedule_refresh(self) -> None:
        """两秒后回读一次真实状态，纠正设备侧自动变化."""
        dev_id = self.dev_id

        async def _refresh() -> None:
            await asyncio.sleep(REFRESH_DELAY)
            try:
                status = await self.account.client.get_status(
                    self.device.get("uuid") or dev_id
                )
            except TmallGenieError as err:
                _LOGGER.debug("回读 %s 状态失败：%s", dev_id, err)
                return
            if status:
                from .api import collect_properties

                self.coordinator.apply_properties(
                    dev_id, collect_properties(status)
                )

        self.hass.async_create_task(_refresh())


def iter_specs(coordinator: TmallGenieCoordinator, platform: str):
    """遍历某个平台需要创建的实体（dev_id, spec）."""
    for dev_id in list(coordinator.device_meta):
        for spec in coordinator.account.specs_for(dev_id):
            if spec.platform == platform:
                yield dev_id, spec
