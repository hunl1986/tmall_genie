"""枚举属性实体（模式类属性做成下拉框）."""
from __future__ import annotations

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import TmallGenieError
from .const import DOMAIN
from .coordinator import TmallGenieCoordinator
from .entity import (
    TmallGenieEntity,
    iter_specs,
    match_option,
    option_command,
)
from .profiles import PROPERTY_LABELS, EntitySpec


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: TmallGenieCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        TmallGenieSelect(coordinator, dev_id, spec)
        for dev_id, spec in iter_specs(coordinator, "select")
    )


class TmallGenieSelect(TmallGenieEntity, SelectEntity):
    """档案里 ``options`` 描述「HA 选项 → 设备取值」."""

    def __init__(
        self, coordinator: TmallGenieCoordinator, dev_id: str, spec: EntitySpec
    ) -> None:
        super().__init__(coordinator, dev_id, spec)
        self._property = str(spec.get("property") or spec.key)
        options = spec.get("options")
        if isinstance(options, dict):
            self._options: dict[str, list[str]] = {
                str(k): [str(x) for x in (v or [])] for k, v in options.items()
            }
            self._attr_options = list(self._options)
        elif isinstance(options, list):
            self._options = {str(v): [str(v)] for v in options}
            self._attr_options = list(self._options)
        else:
            self._options = {}
            self._attr_options = []
        if not self._attr_name:
            self._attr_name = PROPERTY_LABELS.get(self._property, self._property)

    @property
    def current_option(self) -> str | None:
        return match_option(self.prop(self._property), self._options)

    async def async_select_option(self, option: str) -> None:
        value: Any = option_command(option, self._options)
        try:
            await self.async_set_properties({self._property: value})
        except TmallGenieError as err:
            raise HomeAssistantError(str(err)) from err
