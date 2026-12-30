"""空调 / 温控设备实体."""
from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import TmallGenieError
from .const import DOMAIN
from .coordinator import TmallGenieCoordinator
from .entity import (
    TmallGenieEntity,
    coerce_number,
    iter_specs,
    match_option,
    option_command,
    power_command,
    power_is_on,
)
from .profiles import EntitySpec

MODE_TO_HVAC = {
    "cool": HVACMode.COOL,
    "heat": HVACMode.HEAT,
    "auto": HVACMode.AUTO,
    "dry": HVACMode.DRY,
    "fan_only": HVACMode.FAN_ONLY,
}
HVAC_TO_MODE = {v: k for k, v in MODE_TO_HVAC.items()}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: TmallGenieCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        TmallGenieClimate(coordinator, dev_id, spec)
        for dev_id, spec in iter_specs(coordinator, "climate")
    )


class TmallGenieClimate(TmallGenieEntity, ClimateEntity):
    """用 powerstate / mode / temperature / windspeed 驱动的空调."""

    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_target_temperature_step = 1.0

    def __init__(
        self, coordinator: TmallGenieCoordinator, dev_id: str, spec: EntitySpec
    ) -> None:
        super().__init__(coordinator, dev_id, spec)
        self._on_off = self.mapping("on_off")
        self._power_property = self._on_off.get("property") or "powerstate"
        self._target = self.mapping("target_temp")
        self._current = self.mapping("current_temp")
        self._mode = self.mapping("mode")
        self._fan = self.mapping("fan_mode")

        hvac_modes = [HVACMode.OFF]
        if self._mode:
            options = self._mode.get("options") or {}
            hvac_modes.extend(
                MODE_TO_HVAC[key] for key in options if key in MODE_TO_HVAC
            )
        self._attr_hvac_modes = hvac_modes
        features = ClimateEntityFeature(0)
        if self._target:
            features |= ClimateEntityFeature.TARGET_TEMPERATURE
        if self._fan:
            features |= ClimateEntityFeature.FAN_MODE
            self._attr_fan_modes = list((self._fan.get("options") or {}).keys())
        if self._target:
            self._attr_min_temp = float(self._target.get("min") or 16)
            self._attr_max_temp = float(self._target.get("max") or 32)
            self._attr_target_temperature_step = float(self._target.get("step") or 1)
        self._attr_supported_features = features

    # ------------------------------------------------------------ 状态
    @property
    def hvac_mode(self) -> HVACMode | None:
        if not power_is_on(self.prop(self._power_property), self._on_off):
            return HVACMode.OFF
        mode_property = self._mode.get("property") or "mode"
        key = match_option(self.prop(mode_property), self._mode.get("options"))
        return MODE_TO_HVAC.get(key or "", HVACMode.AUTO)

    @property
    def current_temperature(self) -> float | None:
        if not self._current:
            return None
        return coerce_number(self.prop(self._current.get("property") or "currentTemperature"))

    @property
    def target_temperature(self) -> float | None:
        if not self._target:
            return None
        return coerce_number(self.prop(self._target.get("property") or "temperature"))

    @property
    def fan_mode(self) -> str | None:
        if not self._fan:
            return None
        return match_option(
            self.prop(self._fan.get("property") or "windspeed"), self._fan.get("options")
        )

    # ------------------------------------------------------------ 控制
    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        params: dict[str, Any] = {}
        if hvac_mode == HVACMode.OFF:
            params[self._power_property] = power_command(False, self._on_off)
        else:
            params[self._power_property] = power_command(True, self._on_off)
            key = HVAC_TO_MODE.get(hvac_mode)
            if key and self._mode:
                params[self._mode.get("property") or "mode"] = option_command(
                    key, self._mode.get("options")
                )
        await self._async_send(params)

    async def async_set_temperature(self, **kwargs: Any) -> None:
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None or not self._target:
            return
        value: Any = int(round(float(temperature)))
        if self._target.get("decimals"):
            value = round(float(temperature), int(self._target["decimals"]))
        await self._async_send({self._target.get("property") or "temperature": value})

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        if not self._fan:
            return
        await self._async_send(
            {
                self._fan.get("property") or "windspeed": option_command(
                    fan_mode, self._fan.get("options")
                )
            }
        )

    async def async_turn_on(self) -> None:
        await self._async_send({self._power_property: power_command(True, self._on_off)})

    async def async_turn_off(self) -> None:
        await self._async_send({self._power_property: power_command(False, self._on_off)})

    async def _async_send(self, params: dict[str, Any]) -> None:
        try:
            await self.async_set_properties(params)
        except TmallGenieError as err:
            raise HomeAssistantError(str(err)) from err
