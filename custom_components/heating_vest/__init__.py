"""Intégration Home Assistant pour gilet chauffant Bluetooth (appli HEATING VEST)."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import (
    CONF_ADDRESS,
    CONF_BATTERY_CAPACITY,
    CONF_SERVICE,
    DEFAULT_BATTERY_CAPACITY_WH,
    DEFAULT_SERVICE,
    DOMAIN,
)
from .coordinator import VestCoordinator
from .frontend import async_register_card
from .repairs import async_delete_esphome_action_issue

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CLIMATE,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]

type VestConfigEntry = ConfigEntry[VestCoordinator]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Déclare la carte Lovelace."""
    await async_register_card(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: VestConfigEntry) -> bool:
    action = entry.options.get(CONF_SERVICE, entry.data.get(CONF_SERVICE, DEFAULT_SERVICE))
    battery_capacity = float(entry.options.get(CONF_BATTERY_CAPACITY, DEFAULT_BATTERY_CAPACITY_WH))
    coordinator = VestCoordinator(
        hass,
        entry.data[CONF_ADDRESS],
        action.strip() or None,
        name=entry.title,
        entry_id=entry.entry_id,
        battery_capacity_wh=battery_capacity,
    )
    coordinator.async_start()
    entry.runtime_data = coordinator
    entry.async_on_unload(coordinator.async_stop)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_reload(hass: HomeAssistant, entry: VestConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: VestConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: VestConfigEntry) -> None:
    """Nettoie les alertes Repair lorsque l'entrée est supprimée."""
    async_delete_esphome_action_issue(hass, entry.entry_id)
