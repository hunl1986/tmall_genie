"""加湿器 / 除湿机实体."""
from __future__ import annotations

from typing import Any

from homeassistant.components.humidifier import HumidifierEntity, HumidifierEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import TmallGenieError
from .const import DOMAIN
from .coordinator import TmallGenieCoordinator
from .entity import (
    TmallGenieEntity,
    coerce_int,
    iter_specs,
    power_command,
    power_is_on,
)
from .profiles import EntitySpec


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: TmallGenieCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        TmallGenieHumidifier(coordinator, dev_id, spec)
        for dev_id, spec in iter_specs(coordinator, "humidifier")
    )


class TmallGenieHumidifier(TmallGenieEntity, HumidifierEntity):
    """目标湿度用 ``humidity`` 属性表达."""

    _attr_supported_features = HumidifierEntityFeature(0)

    def __init__(
        self, coordinator: TmallGenieCoordinator, dev_id: str, spec: EntitySpec
    ) -> None:
        super().__init__(coordinator, dev_id, spec)
        self._on_off = self.mapping("on_off")
        self._power_property = self._on_off.get("property") or "powerstate"
        self._target = self.mapping("target_humidity")
        self._current = self.mapping("current_humidity")
        if self._target:
            self._attr_min_humidity = int(float(self._target.get("min") or 30))
            self._attr_max_humidity = int(float(self._target.get("max") or 80))

    @property
    def is_on(self) -> bool | None:
        return power_is_on(self.prop(self._power_property), self._on_off)

    @property
    def target_humidity(self) -> int | None:
        if not self._target:
            return None
        return coerce_int(self.prop(self._target.get("property") or "humidity"))

    @property
    def current_humidity(self) -> int | None:
        if not self._current:
            return None
        return coerce_int(self.prop(self._current.get("property") or "currentHumidity"))

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_send({self._power_property: power_command(True, self._on_off)})

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_send({self._power_property: power_command(False, self._on_off)})

    async def async_set_humidity(self, humidity: int) -> None:
        if not self._target:
            return
        await self._async_send({self._target.get("property") or "humidity": int(humidity)})

    async def _async_send(self, params: dict[str, Any]) -> None:
        try:
            await self.async_set_properties(params)
        except TmallGenieError as err:
            raise HomeAssistantError(str(err)) from err
