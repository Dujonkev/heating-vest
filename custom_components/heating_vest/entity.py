"""Entité de base."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .coordinator import VestCoordinator


class VestEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, coordinator: VestCoordinator, key: str) -> None:
        self.coordinator = coordinator
        self._attr_unique_id = f"{coordinator.address}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.address)},
            connections={(CONNECTION_BLUETOOTH, coordinator.address)},
            name=coordinator.name,
            manufacturer="Kangerjian",
            model="HEATING VEST",
        )

    # Entités de diagnostic : rafraîchies périodiquement plutôt qu'à chaque annonce
    _diagnostic_listener = False

    @property
    def available(self) -> bool:
        return self.coordinator.available

    @callback
    def _handle_coordinator_update(self) -> None:
        """Écrit l'état mis à jour dans Home Assistant."""
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            self.coordinator.async_add_listener(
                self._handle_coordinator_update, diagnostic=self._diagnostic_listener
            )
        )
