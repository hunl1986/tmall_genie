"""只读传感器：属性 → 传感器实体."""
from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import TmallGenieCoordinator
from .entity import TmallGenieEntity, coerce_number, iter_specs
from .profiles import (
    PROPERTY_DEVICE_CLASSES,
    PROPERTY_LABELS,
    PROPERTY_UNITS,
    EntitySpec,
)

NUMERIC_DEVICE_CLASSES = {
    "temperature",
    "humidity",
    "battery",
    "power",
    "energy",
    "voltage",
    "current",
    "pm25",
    "pm10",
    "carbon_dioxide",
    "volatile_organic_compounds",
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: TmallGenieCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        TmallGenieSensor(coordinator, dev_id, spec)
        for dev_id, spec in iter_specs(coordinator, "sensor")
    )


class TmallGenieSensor(TmallGenieEntity, SensorEntity):
    """设备属性映射成的传感器."""

    def __init__(
        self, coordinator: TmallGenieCoordinator, dev_id: str, spec: EntitySpec
    ) -> None:
        super().__init__(coordinator, dev_id, spec)
        self._property = str(spec.get("property") or spec.key)
        unit = spec.get("unit") or PROPERTY_UNITS.get(self._property)
        device_class = spec.get("device_class") or PROPERTY_DEVICE_CLASSES.get(self._property)
        if unit:
            self._attr_native_unit_of_measurement = unit
        resolved_class: SensorDeviceClass | None = None
        if device_class:
            try:
                resolved_class = SensorDeviceClass(device_class)
            except ValueError:
                resolved_class = None
        self._attr_device_class = resolved_class
        if resolved_class is not None and resolved_class.value in NUMERIC_DEVICE_CLASSES:
            self._attr_state_class = SensorStateClass.MEASUREMENT
        elif spec.get("state_class"):
            self._attr_state_class = SensorStateClass.MEASUREMENT
        if not getattr(self, "_attr_name", None):
            self._attr_name = PROPERTY_LABELS.get(self._property, self._property)
        value_map = spec.get("value_map")
        self._value_map: dict[str, str] = value_map if isinstance(value_map, dict) else {}

    @property
    def native_value(self) -> Any:
        raw = self.prop(self._property)
        if raw is None:
            return None
        if self._value_map:
            return self._value_map.get(str(raw), str(raw))
        if getattr(self, "_attr_state_class", None) is SensorStateClass.MEASUREMENT:
            number = coerce_number(raw)
            return number if number is not None else str(raw)
        number = coerce_number(raw)
        if number is not None and isinstance(raw, (int, float)):
            return number
        return str(raw)
