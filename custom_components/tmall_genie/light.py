"""灯类实体：开关、亮度、色温、颜色."""
from __future__ import annotations

import colorsys
from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_HS_COLOR,
    ColorMode,
    LightEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import TmallGenieError
from .const import DOMAIN
from .coordinator import TmallGenieCoordinator
from .entity import TmallGenieEntity, coerce_int, iter_specs, power_command, power_is_on
from .profiles import EntitySpec

DEFAULT_MIN_KELVIN = 1000
DEFAULT_MAX_KELVIN = 10000


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: TmallGenieCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        TmallGenieLight(coordinator, dev_id, spec)
        for dev_id, spec in iter_specs(coordinator, "light")
    )


class TmallGenieLight(TmallGenieEntity, LightEntity):
    """天猫精灵灯."""

    def __init__(
        self, coordinator: TmallGenieCoordinator, dev_id: str, spec: EntitySpec
    ) -> None:
        super().__init__(coordinator, dev_id, spec)
        self._on_off = self.mapping("on_off")
        self._power_property = self._on_off.get("property") or "powerstate"
        self._brightness = self.mapping("brightness")
        self._color_temp = self.mapping("color_temp")
        self._color = self.mapping("color")

        modes: list[ColorMode] = []
        if self._color:
            modes.append(ColorMode.HS)
        if self._color_temp:
            modes.append(ColorMode.COLOR_TEMP)
        if self._brightness:
            modes.append(ColorMode.BRIGHTNESS)
        if not modes:
            modes.append(ColorMode.ONOFF)
        self._attr_supported_color_modes = set(modes)
        self._attr_color_mode = modes[0]
        if self._color_temp:
            self._attr_min_color_temp_kelvin = int(
                float(self._color_temp.get("min") or DEFAULT_MIN_KELVIN)
            )
            self._attr_max_color_temp_kelvin = int(
                float(self._color_temp.get("max") or DEFAULT_MAX_KELVIN)
            )

    # ------------------------------------------------------------ 状态
    @property
    def is_on(self) -> bool | None:
        return power_is_on(self.prop(self._power_property), self._on_off)

    @property
    def brightness(self) -> int | None:
        if not self._brightness:
            return None
        raw = coerce_int(self.prop(self._brightness.get("property") or "brightness"))
        if raw is None:
            return None
        low = int(float(self._brightness.get("min") or 1))
        high = int(float(self._brightness.get("max") or 100))
        if high <= low:
            return None
        # 天猫精灵亮度是 1-100，HA 需要 0-255
        return max(0, min(255, int(round((raw - low) / (high - low) * 255))))

    @property
    def color_temp_kelvin(self) -> int | None:
        if not self._color_temp:
            return None
        return coerce_int(self.prop(self._color_temp.get("property") or "colorTemperature"))

    @property
    def hs_color(self) -> tuple[float, float] | None:
        if not self._color:
            return None
        raw = self.prop(self._color.get("property") or "color")
        rgb = _parse_color(raw)
        if rgb is None:
            return None
        hue, saturation, _ = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
        return (round(hue * 360, 1), round(saturation * 100, 1))

    # ------------------------------------------------------------ 控制
    async def async_turn_on(self, **kwargs: Any) -> None:
        params: dict[str, Any] = {
            self._power_property: power_command(True, self._on_off)
        }
        if ATTR_BRIGHTNESS in kwargs and self._brightness:
            low = int(float(self._brightness.get("min") or 1))
            high = int(float(self._brightness.get("max") or 100))
            value = int(round(kwargs[ATTR_BRIGHTNESS] / 255 * (high - low) + low))
            params[self._brightness.get("property") or "brightness"] = max(low, min(high, value))
        if ATTR_COLOR_TEMP_KELVIN in kwargs and self._color_temp:
            params[self._color_temp.get("property") or "colorTemperature"] = int(
                kwargs[ATTR_COLOR_TEMP_KELVIN]
            )
        if ATTR_HS_COLOR in kwargs and self._color:
            params[self._color.get("property") or "color"] = _to_color(
                kwargs[ATTR_HS_COLOR]
            )
        await self._async_send(params)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_send({self._power_property: power_command(False, self._on_off)})

    async def _async_send(self, params: dict[str, Any]) -> None:
        try:
            await self.async_set_properties(params)
        except TmallGenieError as err:
            raise HomeAssistantError(str(err)) from err


def _parse_color(raw: Any) -> tuple[int, int, int] | None:
    """把设备颜色属性解析成 RGB：支持 0xRRGGBB / "#RRGGBB" / "R,G,B"."""
    if isinstance(raw, (list, tuple)) and len(raw) == 3:
        try:
            return tuple(int(v) for v in raw)  # type: ignore[return-value]
        except (TypeError, ValueError):
            return None
    if isinstance(raw, int):
        return ((raw >> 16) & 0xFF, (raw >> 8) & 0xFF, raw & 0xFF)
    if isinstance(raw, str):
        text = raw.strip()
        if "," in text:
            parts = [p.strip() for p in text.split(",")]
            if len(parts) == 3:
                try:
                    return tuple(int(float(p)) for p in parts)  # type: ignore[return-value]
                except ValueError:
                    return None
        text = text.lstrip("#")
        if text.lower().startswith("0x"):
            text = text[2:]
        if len(text) == 6:
            try:
                value = int(text, 16)
            except ValueError:
                return None
            return ((value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF)
    return None


def _to_color(hs: tuple[float, float]) -> int:
    """HA 的 HS 颜色 → 天猫精灵的 24 位整型."""
    hue, saturation = hs
    r, g, b = colorsys.hsv_to_rgb(hue / 360, saturation / 100, 1.0)
    return (int(r * 255) << 16) | (int(g * 255) << 8) | int(b * 255)
