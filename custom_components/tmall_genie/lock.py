"""门锁实体."""
from __future__ import annotations

from typing import Any

from homeassistant.components.lock import LockEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import TmallGenieError
from .const import DOMAIN
from .coordinator import TmallGenieCoordinator
from .entity import TmallGenieEntity, iter_specs
from .profiles import EntitySpec

DEFAULT_LOCKED = ("on", "1", "lock", "locked")
DEFAULT_UNLOCKED = ("off", "0", "unlock", "unlocked")


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: TmallGenieCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        TmallGenieLock(coordinator, dev_id, spec)
        for dev_id, spec in iter_specs(coordinator, "lock")
    )


class TmallGenieLock(TmallGenieEntity, LockEntity):
    """锁状态用属性值区分（档案里可用 locked / unlocked 覆盖）."""

    def __init__(
        self, coordinator: TmallGenieCoordinator, dev_id: str, spec: EntitySpec
    ) -> None:
        super().__init__(coordinator, dev_id, spec)
        self._on_off = self.mapping("on_off")
        self._property = self._on_off.get("property") or "powerstate"
        locked = spec.get("locked") or DEFAULT_LOCKED
        unlocked = spec.get("unlocked") or DEFAULT_UNLOCKED
        self._locked_values = {str(v).strip().lower() for v in locked}
        self._unlocked_values = {str(v).strip().lower() for v in unlocked}

    @property
    def is_locked(self) -> bool | None:
        raw = self.prop(self._property)
        if raw is None:
            return None
        text = str(raw).strip().lower()
        if text in self._locked_values:
            return True
        if text in self._unlocked_values:
            return False
        return None

    async def async_lock(self, **kwargs: Any) -> None:
        await self._async_send(sorted(self._locked_values)[0])

    async def async_unlock(self, **kwargs: Any) -> None:
        await self._async_send(sorted(self._unlocked_values)[0])

    async def _async_send(self, value: str) -> None:
        try:
            await self.async_set_properties({self._property: value})
        except TmallGenieError as err:
            raise HomeAssistantError(str(err)) from err
