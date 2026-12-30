"""二元传感器：人体、门窗、烟雾、水浸等."""
from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import TmallGenieCoordinator
from .entity import TmallGenieEntity, iter_specs
from .profiles import PROPERTY_LABELS, EntitySpec

DEFAULT_ON_VALUES = ("1", "on", "true", "open", "alarm", "detected", "detect")


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: TmallGenieCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        TmallGenieBinarySensor(coordinator, dev_id, spec)
        for dev_id, spec in iter_specs(coordinator, "binary_sensor")
    )


class TmallGenieBinarySensor(TmallGenieEntity, BinarySensorEntity):
    """属性值命中 on 列表即为「检测到」."""

    def __init__(
        self, coordinator: TmallGenieCoordinator, dev_id: str, spec: EntitySpec
    ) -> None:
        super().__init__(coordinator, dev_id, spec)
        self._property = str(spec.get("property") or spec.key)
        on_values = spec.get("on")
        if isinstance(on_values, (list, tuple)) and on_values:
            self._on_values = {str(v).strip().lower() for v in on_values}
        else:
            self._on_values = set(DEFAULT_ON_VALUES)
        device_class = spec.get("device_class")
        if device_class:
            try:
                self._attr_device_class = BinarySensorDeviceClass(device_class)
            except ValueError:
                self._attr_device_class = None
        if not self._attr_name:
            self._attr_name = PROPERTY_LABELS.get(self._property, self._property)

    @property
    def is_on(self) -> bool | None:
        raw = self.prop(self._property)
        if raw is None:
            return None
        return str(raw).strip().lower() in self._on_values
