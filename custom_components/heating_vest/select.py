"""Sélecteur de niveau de chauffe."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import VestConfigEntry
from .const import LEVEL_TEMPS
from .entity import VestEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: VestConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([VestLevelSelect(entry.runtime_data, "level")])


class VestLevelSelect(VestEntity, SelectEntity):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._attr_options = list(LEVEL_TEMPS)

    @property
    def current_option(self) -> str | None:
        level = str(self.coordinator.state.level)
        return level if level in LEVEL_TEMPS else None

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_set_level(option)
