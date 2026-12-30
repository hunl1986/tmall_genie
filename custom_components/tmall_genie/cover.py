"""窗帘 / 晾衣架等开合类实体."""
from __future__ import annotations

from typing import Any

from homeassistant.components.cover import (
    ATTR_POSITION,
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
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
        TmallGenieCover(coordinator, dev_id, spec)
        for dev_id, spec in iter_specs(coordinator, "cover")
    )


class TmallGenieCover(TmallGenieEntity, CoverEntity):
    """优先用 ``position``，没有位置属性时退化为开/关指令."""

    _attr_device_class = CoverDeviceClass.CURTAIN

    def __init__(
        self, coordinator: TmallGenieCoordinator, dev_id: str, spec: EntitySpec
    ) -> None:
        super().__init__(coordinator, dev_id, spec)
        self._position = self.mapping("position")
        self._on_off = self.mapping("on_off")
        self._power_property = self._on_off.get("property") or "powerstate"

        features = CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE
        if self._position:
            features |= CoverEntityFeature.SET_POSITION
            self._attr_min_position = int(float(self._position.get("min") or 0))
            self._attr_max_position = int(float(self._position.get("max") or 100))
        self._attr_supported_features = features

    # ------------------------------------------------------------ 状态
    @property
    def current_cover_position(self) -> int | None:
        if not self._position:
            return None
        return coerce_int(self.prop(self._position.get("property") or "position"))

    @property
    def is_closed(self) -> bool | None:
        if self._position:
            position = self.current_cover_position
            if position is None:
                return None
            closed_value = int(float(self._position.get("closed") or 0))
            return position <= closed_value
        if self._on_off:
            return not bool(power_is_on(self.prop(self._power_property), self._on_off))
        return None

    # ------------------------------------------------------------ 控制
    async def async_open_cover(self, **kwargs: Any) -> None:
        await self._async_move("open")

    async def async_close_cover(self, **kwargs: Any) -> None:
        await self._async_move("close")

    async def async_set_cover_position(self, **kwargs: Any) -> None:
        if not self._position:
            position = kwargs.get(ATTR_POSITION)
            await self._async_move("open" if (position or 0) >= 50 else "close")
            return
        position = int(kwargs.get(ATTR_POSITION) or 0)
        await self._async_send(
            {self._position.get("property") or "position": position}
        )

    async def _async_move(self, direction: str) -> None:
        if self._position:
            key = "opened" if direction == "open" else "closed"
            value = int(float(self._position.get(key) or (100 if direction == "open" else 0)))
            await self._async_send({self._position.get("property") or "position": value})
            return
        await self._async_send(
            {self._power_property: power_command(direction == "open", self._on_off)}
        )

    async def _async_send(self, params: dict[str, Any]) -> None:
        try:
            await self.async_set_properties(params)
        except TmallGenieError as err:
            raise HomeAssistantError(str(err)) from err
