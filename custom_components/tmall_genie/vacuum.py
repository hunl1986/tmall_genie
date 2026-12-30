"""扫地机器人实体."""
from __future__ import annotations

from typing import Any

from homeassistant.components.vacuum import (
    StateVacuumEntity,
    VacuumActivity,
    VacuumEntityFeature,
)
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
    power_command,
    power_is_on,
)
from .profiles import EntitySpec

STATUS_TO_ACTIVITY = {
    "cleaning": VacuumActivity.CLEANING,
    "sweep": VacuumActivity.CLEANING,
    "清扫": VacuumActivity.CLEANING,
    "docked": VacuumActivity.DOCKED,
    "charge": VacuumActivity.DOCKED,
    "charging": VacuumActivity.DOCKED,
    "回充": VacuumActivity.DOCKED,
    "paused": VacuumActivity.PAUSED,
    "pause": VacuumActivity.PAUSED,
    "returning": VacuumActivity.RETURNING,
    "error": VacuumActivity.ERROR,
    "fault": VacuumActivity.ERROR,
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: TmallGenieCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        TmallGenieVacuum(coordinator, dev_id, spec)
        for dev_id, spec in iter_specs(coordinator, "vacuum")
    )


class TmallGenieVacuum(TmallGenieEntity, StateVacuumEntity):
    """天猫精灵扫地机：开工 / 暂停 / 回充."""

    def __init__(
        self, coordinator: TmallGenieCoordinator, dev_id: str, spec: EntitySpec
    ) -> None:
        super().__init__(coordinator, dev_id, spec)
        self._on_off = self.mapping("on_off")
        self._power_property = self._on_off.get("property") or "powerstate"
        self._status = self.mapping("status")
        self._fan_speed = self.mapping("fan_speed")
        features = (
            VacuumEntityFeature.START
            | VacuumEntityFeature.STOP
            | VacuumEntityFeature.RETURN_HOME
            | VacuumEntityFeature.TURN_ON
            | VacuumEntityFeature.TURN_OFF
            | VacuumEntityFeature.BATTERY
        )
        if self._fan_speed:
            features |= VacuumEntityFeature.FAN_SPEED
            self._attr_fan_speed_list = list((self._fan_speed.get("options") or {}).keys())
        self._attr_supported_features = features

    @property
    def activity(self) -> VacuumActivity | None:
        if not power_is_on(self.prop(self._power_property), self._on_off):
            return VacuumActivity.IDLE
        if not self._status:
            return None
        raw = str(self.prop(self._status.get("property") or "workStatus") or "").strip().lower()
        if not raw:
            return None
        if raw in STATUS_TO_ACTIVITY:
            return STATUS_TO_ACTIVITY[raw]
        for key, activity in STATUS_TO_ACTIVITY.items():
            if key in raw:
                return activity
        return None

    @property
    def fan_speed(self) -> str | None:
        if not self._fan_speed:
            return None
        return match_option(
            self.prop(self._fan_speed.get("property") or "cleanMode"),
            self._fan_speed.get("options"),
        )

    @property
    def battery_level(self) -> int | None:
        from .entity import coerce_int

        return coerce_int(self.prop("batteryPercentage"))

    async def async_start(self) -> None:
        await self._async_send({self._power_property: power_command(True, self._on_off)})

    async def async_stop(self, **kwargs: Any) -> None:
        await self._async_send({self._power_property: power_command(False, self._on_off)})

    async def async_return_to_base(self, **kwargs: Any) -> None:
        command = self.spec.get("return_command")
        params = command if isinstance(command, dict) and command else {
            self._power_property: power_command(False, self._on_off)
        }
        await self._async_send(params)

    async def async_turn_on(self) -> None:
        await self.async_start()

    async def async_turn_off(self) -> None:
        await self.async_stop()

    async def async_set_fan_speed(self, fan_speed: str) -> None:
        if not self._fan_speed:
            return
        await self._async_send(
            {
                self._fan_speed.get("property") or "cleanMode": option_command(
                    fan_speed, self._fan_speed.get("options")
                )
            }
        )

    async def _async_send(self, params: dict[str, Any]) -> None:
        try:
            await self.async_set_properties(params)
        except TmallGenieError as err:
            raise HomeAssistantError(str(err)) from err
