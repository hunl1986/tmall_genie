"""音箱 / 电视等媒体播放器实体（开关 + 音量）."""
from __future__ import annotations

from typing import Any

from homeassistant.components.media_player import (
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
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
        TmallGenieMediaPlayer(coordinator, dev_id, spec)
        for dev_id, spec in iter_specs(coordinator, "media_player")
    )


class TmallGenieMediaPlayer(TmallGenieEntity, MediaPlayerEntity):
    """天猫精灵设备里能出声/出画面的那一类."""

    _attr_media_content_type = "music"

    def __init__(
        self, coordinator: TmallGenieCoordinator, dev_id: str, spec: EntitySpec
    ) -> None:
        super().__init__(coordinator, dev_id, spec)
        self._on_off = self.mapping("on_off")
        self._power_property = self._on_off.get("property") or "powerstate"
        self._volume = self.mapping("volume")
        features = MediaPlayerEntityFeature.TURN_ON | MediaPlayerEntityFeature.TURN_OFF
        if self._volume:
            features |= MediaPlayerEntityFeature.VOLUME_SET
            features |= MediaPlayerEntityFeature.VOLUME_STEP
        self._attr_supported_features = features

    @property
    def state(self) -> MediaPlayerState:
        return MediaPlayerState.ON if self.is_on else MediaPlayerState.OFF

    @property
    def is_on(self) -> bool | None:
        return power_is_on(self.prop(self._power_property), self._on_off)

    @property
    def volume_level(self) -> float | None:
        if not self._volume:
            return None
        raw = coerce_int(self.prop(self._volume.get("property") or "volume"))
        if raw is None:
            return None
        high = float(self._volume.get("max") or 100)
        if high <= 0:
            return None
        return max(0.0, min(1.0, raw / high))

    async def async_turn_on(self) -> None:
        await self._async_send({self._power_property: power_command(True, self._on_off)})

    async def async_turn_off(self) -> None:
        await self._async_send({self._power_property: power_command(False, self._on_off)})

    async def async_set_volume_level(self, volume: float) -> None:
        if not self._volume:
            return
        high = float(self._volume.get("max") or 100)
        await self._async_send(
            {self._volume.get("property") or "volume": int(round(volume * high))}
        )

    async def async_volume_up(self) -> None:
        current = self.volume_level or 0
        await self.async_set_volume_level(min(1.0, current + 0.05))

    async def async_volume_down(self) -> None:
        current = self.volume_level or 0
        await self.async_set_volume_level(max(0.0, current - 0.05))

    async def _async_send(self, params: dict[str, Any]) -> None:
        try:
            await self.async_set_properties(params)
        except TmallGenieError as err:
            raise HomeAssistantError(str(err)) from err
