"""Diagnostics du gilet (adresse Bluetooth masquée)."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import VestConfigEntry
from .const import CONF_ADDRESS

TO_REDACT = {CONF_ADDRESS, "unique_id", "title"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: VestConfigEntry
) -> dict[str, Any]:
    coordinator = entry.runtime_data
    return {
        "entry": async_redact_data(entry.as_dict(), TO_REDACT),
        "transport": coordinator.transport_name,
        "transport_info": coordinator.transport_info,
        "available": coordinator.available,
        "last_seen_at": coordinator.last_seen_at,
        "rssi": coordinator.rssi,
        "last_command_status": coordinator.last_command_status,
        "battery": {
            "percent": coordinator.battery_percent,
            "used_wh": round(coordinator.battery_used_wh, 2),
            "capacity_wh": coordinator.battery_capacity_wh,
        },
        "state": asdict(coordinator.state),
    }
