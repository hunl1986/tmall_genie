"""风扇 / 空气净化器实体."""
from __future__ import annotations

from typing import Any

from homeassistant.components.fan import FanEntity, FanEntityFeature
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
    match_option,
    option_command,
    power_command,
    power_is_on,
)
from .profiles import EntitySpec


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: TmallGenieCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        TmallGenieFan(coordinator, dev_id, spec)
        for dev_id, spec in iter_specs(coordinator, "fan")
    )


class TmallGenieFan(TmallGenieEntity, FanEntity):
    """风速用 ``brightness`` / ``windspeed`` 表达."""

    def __init__(
        self, coordinator: TmallGenieCoordinator, dev_id: str, spec: EntitySpec
    ) -> None:
        super().__init__(coordinator, dev_id, spec)
        self._on_off = self.mapping("on_off")
        self._power_property = self._on_off.get("property") or "powerstate"
        self._percentage = self.mapping("percentage")
        self._preset = self.mapping("preset")

        features = FanEntityFeature.TURN_ON | FanEntityFeature.TURN_OFF
        if self._percentage:
            features |= FanEntityFeature.SET_SPEED
        if self._preset:
            features |= FanEntityFeature.PRESET_MODE
            self._attr_preset_modes = list((self._preset.get("options") or {}).keys())
        self._attr_supported_features = features

    @property
    def is_on(self) -> bool | None:
        return power_is_on(self.prop(self._power_property), self._on_off)

    @property
    def percentage(self) -> int | None:
        if not self._percentage:
            return None
        return coerce_int(self.prop(self._percentage.get("property") or "brightness"))

    @property
    def preset_mode(self) -> str | None:
        if not self._preset:
            return None
        return match_option(
            self.prop(self._preset.get("property") or "windspeed"),
            self._preset.get("options"),
        )

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs: Any,
    ) -> None:
        params: dict[str, Any] = {
            self._power_property: power_command(True, self._on_off)
        }
        if percentage is not None and self._percentage:
            params[self._percentage.get("property") or "brightness"] = int(percentage)
        if preset_mode and self._preset:
            params[self._preset.get("property") or "windspeed"] = option_command(
                preset_mode, self._preset.get("options")
            )
        await self._async_send(params)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_send({self._power_property: power_command(False, self._on_off)})

    async def async_set_percentage(self, percentage: int) -> None:
        if not self._percentage:
            return
        await self._async_send(
            {self._percentage.get("property") or "brightness": int(percentage)}
        )

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        if not self._preset:
            return
        await self._async_send(
            {
                self._preset.get("property") or "windspeed": option_command(
                    preset_mode, self._preset.get("options")
                )
            }
        )

    async def _async_send(self, params: dict[str, Any]) -> None:
        try:
            await self.async_set_properties(params)
        except TmallGenieError as err:
            raise HomeAssistantError(str(err)) from err
