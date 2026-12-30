"""数值属性实体（自定义档案里给某个属性做滑杆/输入框）."""
from __future__ import annotations

from typing import Any

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import TmallGenieError
from .const import DOMAIN
from .coordinator import TmallGenieCoordinator
from .entity import TmallGenieEntity, coerce_number, iter_specs
from .profiles import PROPERTY_LABELS, EntitySpec


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: TmallGenieCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        TmallGenieNumber(coordinator, dev_id, spec)
        for dev_id, spec in iter_specs(coordinator, "number")
    )


class TmallGenieNumber(TmallGenieEntity, NumberEntity):
    """可读写的数值属性."""

    _attr_mode = NumberMode.SLIDER

    def __init__(
        self, coordinator: TmallGenieCoordinator, dev_id: str, spec: EntitySpec
    ) -> None:
        super().__init__(coordinator, dev_id, spec)
        self._property = str(spec.get("property") or spec.key)
        self._attr_native_min_value = float(spec.get("min") or 0)
        self._attr_native_max_value = float(spec.get("max") or 100)
        self._attr_native_step = float(spec.get("step") or 1)
        if spec.get("unit"):
            self._attr_native_unit_of_measurement = str(spec["unit"])
        if not self._attr_name:
            self._attr_name = PROPERTY_LABELS.get(self._property, self._property)

    @property
    def native_value(self) -> float | None:
        return coerce_number(self.prop(self._property))

    async def async_set_native_value(self, value: float) -> None:
        self._attr_native_value = value
        payload: Any = int(round(value)) if self._attr_native_step >= 1 else value
        try:
            await self.async_set_properties({self._property: payload})
        except TmallGenieError as err:
            raise HomeAssistantError(str(err)) from err
