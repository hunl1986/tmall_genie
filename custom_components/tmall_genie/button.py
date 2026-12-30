"""按钮实体：执行档案里写好的固定指令（一键场景 / 回充等）."""
from __future__ import annotations

from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import TmallGenieError
from .const import DOMAIN
from .coordinator import TmallGenieCoordinator
from .entity import TmallGenieEntity, iter_specs
from .profiles import EntitySpec


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: TmallGenieCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        TmallGenieButton(coordinator, dev_id, spec)
        for dev_id, spec in iter_specs(coordinator, "button")
    )


class TmallGenieButton(TmallGenieEntity, ButtonEntity):
    """按一次下发一组属性."""

    def __init__(
        self, coordinator: TmallGenieCoordinator, dev_id: str, spec: EntitySpec
    ) -> None:
        super().__init__(coordinator, dev_id, spec)
        command = spec.get("command")
        self._command: dict[str, Any] = command if isinstance(command, dict) else {}

    async def async_press(self) -> None:
        if not self._command:
            raise HomeAssistantError("按钮没有配置指令")
        try:
            await self.async_set_properties(dict(self._command))
        except TmallGenieError as err:
            raise HomeAssistantError(str(err)) from err
