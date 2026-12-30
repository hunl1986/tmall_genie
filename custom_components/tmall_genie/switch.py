"""开关类实体（灯以外的通断设备）."""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import TmallGenieError
from .const import DOMAIN
from .coordinator import TmallGenieCoordinator
from .entity import TmallGenieEntity, iter_specs, power_command, power_is_on
from .profiles import EntitySpec


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: TmallGenieCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        TmallGenieSwitch(coordinator, dev_id, spec)
        for dev_id, spec in iter_specs(coordinator, "switch")
    )


class TmallGenieSwitch(TmallGenieEntity, SwitchEntity):
    """用 ``powerstate`` 属性控制的开关."""

    def __init__(
        self, coordinator: TmallGenieCoordinator, dev_id: str, spec: EntitySpec
    ) -> None:
        super().__init__(coordinator, dev_id, spec)
        self._on_off = self.mapping("on_off")
        self._property = self._on_off.get("property") or "powerstate"
        if not self.spec.name:
            self._attr_icon = None

    @property
    def is_on(self) -> bool | None:
        return power_is_on(self.prop(self._property), self._on_off)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_switch(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_switch(False)

    async def _async_switch(self, on: bool) -> None:
        try:
            await self.async_set_properties(
                {self._property: power_command(on, self._on_off)}
            )
        except TmallGenieError as err:
            raise HomeAssistantError(str(err)) from err
