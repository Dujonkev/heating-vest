"""Tests du config flow : saisie manuelle, découverte Bluetooth, options."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.heating_vest.const import (
    CONF_BATTERY_CAPACITY,
    CONF_SERVICE,
    DEFAULT_BATTERY_CAPACITY_WH,
    DOMAIN,
)

from .conftest import ADDRESS, FakeServiceInfo

SETUP = "custom_components.heating_vest.async_setup_entry"
ACTION = "esphome.gilet_chauffant_ble_send_adv"


async def test_user_flow_validates(hass: HomeAssistant) -> None:
    with patch(
        "custom_components.heating_vest.config_flow.async_discovered_service_info",
        return_value=[FakeServiceInfo(raw=None)],
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"address": "pas une mac", "esphome_action": ACTION}
    )
    assert result["errors"] == {"address": "invalid_address"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"address": ADDRESS, "esphome_action": "sans point"}
    )
    assert result["errors"] == {"esphome_action": "invalid_action"}

    with patch(SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"address": ADDRESS.lower().replace(":", "-"), "esphome_action": ACTION},
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Heating Vest CD:C0"
    assert result["data"] == {"address": ADDRESS, "esphome_action": ACTION}


async def test_user_flow_custom_name_and_without_action(hass: HomeAssistant) -> None:
    """Nom personnalisé + action vide (adaptateur Bluetooth local)."""
    with patch(
        "custom_components.heating_vest.config_flow.async_discovered_service_info",
        return_value=[],
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
    with patch(SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"address": ADDRESS, "name": "Gilet Scooter", "esphome_action": ""},
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Gilet Scooter"
    assert result["data"]["esphome_action"] == ""


async def test_bluetooth_discovery(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_BLUETOOTH},
        data=FakeServiceInfo(raw=None),
    )
    assert result["step_id"] == "confirm"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"esphome_action": "ESPHOME.Mauvais"}
    )
    assert result["errors"] == {"esphome_action": "invalid_action"}
    with patch(SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"esphome_action": ACTION}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Heating Vest CD:C0"
    assert result["data"]["address"] == ADDRESS


async def test_already_configured(hass: HomeAssistant) -> None:
    MockConfigEntry(domain=DOMAIN, unique_id=ADDRESS, data={"address": ADDRESS}).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_BLUETOOTH},
        data=FakeServiceInfo(raw=None),
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, data={"address": ADDRESS, "esphome_action": ACTION}
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"esphome_action": "invalide"}
    )
    assert result["errors"] == {"esphome_action": "invalid_action"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"esphome_action": "esphome.autre_esp_send_adv", CONF_BATTERY_CAPACITY: 1.0},
    )
    assert result["errors"] == {CONF_BATTERY_CAPACITY: "invalid_battery_capacity"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"esphome_action": "esphome.autre_esp_send_adv", CONF_BATTERY_CAPACITY: 45.0},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {
        CONF_SERVICE: "esphome.autre_esp_send_adv",
        CONF_BATTERY_CAPACITY: 45.0,
    }


async def test_options_default_battery_capacity(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, data={"address": ADDRESS, "esphome_action": ACTION}
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"esphome_action": ACTION}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_BATTERY_CAPACITY] == DEFAULT_BATTERY_CAPACITY_WH
