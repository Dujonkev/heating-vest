"""Boutons d'action rapide : préchauffage Boost et réinitialisation batterie."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import VestConfigEntry
from .entity import VestEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: VestConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [
            VestBoostButton(coordinator, "boost"),
            VestResetBatteryButton(coordinator, "reset_battery"),
        ]
    )


class VestBoostButton(VestEntity, ButtonEntity):
    """Préchauffage rapide en 1 clic : 60 °C (niveau 3) pendant 15 minutes."""

    async def async_press(self) -> None:
        await self.coordinator.async_boost()


class VestResetBatteryButton(VestEntity, ButtonEntity):
    """Indique que la power bank a été rechargée à 100 %."""

    _attr_entity_category = EntityCategory.CONFIG

    @property
    def available(self) -> bool:
        return True

    async def async_press(self) -> None:
        self.coordinator.async_reset_battery()
