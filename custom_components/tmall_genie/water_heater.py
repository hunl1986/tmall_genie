"""热水器实体（开关 + 目标温度）."""
from __future__ import annotations

from typing import Any

from homeassistant.components.water_heater import (
    WaterHeaterEntity,
    WaterHeaterEntityFeature,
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
    power_command,
    power_is_on,
)
from .profiles import EntitySpec

STATE_OFF = "off"
STATE_HEAT = "heat"


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: TmallGenieCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        TmallGenieWaterHeater(coordinator, dev_id, spec)
        for dev_id, spec in iter_specs(coordinator, "water_heater")
    )


class TmallGenieWaterHeater(TmallGenieEntity, WaterHeaterEntity):
    """热水器：开关 + 设定温度."""

    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_operation_list = [STATE_OFF, STATE_HEAT]
    _attr_supported_features = (
        WaterHeaterEntityFeature.TARGET_TEMPERATURE
        | WaterHeaterEntityFeature.OPERATION_MODE
    )

    def __init__(
        self, coordinator: TmallGenieCoordinator, dev_id: str, spec: EntitySpec
    ) -> None:
        super().__init__(coordinator, dev_id, spec)
        self._on_off = self.mapping("on_off")
        self._power_property = self._on_off.get("property") or "powerstate"
        self._target = self.mapping("target_temp")
        self._current = self.mapping("current_temp")
        if self._target:
            self._attr_min_temp = float(self._target.get("min") or 30)
            self._attr_max_temp = float(self._target.get("max") or 75)
            self._attr_target_temperature_step = float(self._target.get("step") or 1)

    @property
    def current_operation(self) -> str | None:
        return STATE_HEAT if power_is_on(self.prop(self._power_property), self._on_off) else STATE_OFF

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

    async def async_set_temperature(self, **kwargs: Any) -> None:
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None or not self._target:
            return
        await self._async_send(
            {self._target.get("property") or "temperature": int(round(float(temperature)))}
        )

    async def async_set_operation_mode(self, operation_mode: str) -> None:
        await self._async_send(
            {self._power_property: power_command(operation_mode != STATE_OFF, self._on_off)}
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
