"""Tests du config flow : saisie manuelle, découverte Bluetooth, options."""
from __future__ import annotations

from unittest.mock import patch

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.heating_vest.const import DOMAIN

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
    assert result["data"] == {"address": ADDRESS, "esphome_action": ACTION}


async def test_user_flow_without_action(hass: HomeAssistant) -> None:
    """Action vide : adaptateur Bluetooth local."""
    with patch(
        "custom_components.heating_vest.config_flow.async_discovered_service_info",
        return_value=[],
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
    with patch(SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"address": ADDRESS, "esphome_action": ""}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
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
        result["flow_id"], {"esphome_action": "esphome.autre_esp_send_adv"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {"esphome_action": "esphome.autre_esp_send_adv"}
