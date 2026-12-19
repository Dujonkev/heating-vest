"""Tests de bout en bout : entités, disponibilité, commandes."""
from __future__ import annotations

from datetime import timedelta, UTC
from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_RECONFIGURE
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.heating_vest.const import CMD_POWER, CMD_TEMP, DOMAIN
from custom_components.heating_vest.coordinator import state_from_status

from .conftest import ADDRESS, FakeTransport, adv, status_bytes


@pytest.fixture(autouse=True)
def fast_confirm():
    with patch("custom_components.heating_vest.coordinator.CONFIRM_INTERVAL", 0.01):
        yield


@pytest.fixture
async def setup(hass: HomeAssistant, fake_bluetooth):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Gilet chauffant",
        unique_id=ADDRESS,
        data={"address": ADDRESS, "esphome_action": "esphome.gilet_chauffant_ble_send_adv"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data
    transport = FakeTransport()
    coordinator._transport = transport
    return entry, coordinator, transport, fake_bluetooth["callback"]


def _eid(hass: HomeAssistant, domain: str, key: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"{ADDRESS}_{key}")
    assert entity_id, key
    return entity_id


async def test_state_from_advertisements(hass: HomeAssistant, setup) -> None:
    _, _, _, push = setup
    power = _eid(hass, "switch", "power")
    assert hass.states.get(power).state == STATE_UNAVAILABLE  # rien reçu encore

    push(adv(power=True, level=3, temperature=60, timer_s=1200, rssi=-71), None)
    await hass.async_block_till_done()
    assert hass.states.get(power).state == "on"
    assert hass.states.get(_eid(hass, "select", "level")).state == "3"
    assert hass.states.get(_eid(hass, "sensor", "setpoint")).state == "60"
    assert hass.states.get(_eid(hass, "number", "timer")).state == "20"
    assert hass.states.get(_eid(hass, "binary_sensor", "in_range")).state == "on"

    from custom_components.heating_vest.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    entry = setup[0]
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert ADDRESS not in str(diag)
    assert diag["state"]["level"] == 3


async def test_goes_unavailable_without_advertisements(hass: HomeAssistant, setup, freezer) -> None:
    _, coordinator, _, push = setup
    push(adv(power=False), None)
    await hass.async_block_till_done()
    power = _eid(hass, "switch", "power")
    assert hass.states.get(power).state == "off"

    # Le gilet s'éteint : plus aucune annonce depuis 2 min. Avant 0.3.0,
    # l'état restait figé indéfiniment.
    coordinator.last_seen -= 120
    freezer.tick(timedelta(seconds=31))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(power).state == STATE_UNAVAILABLE
    # Le capteur « à portée » reste disponible et passe à off.
    assert hass.states.get(_eid(hass, "binary_sensor", "in_range")).state == "off"
    # La dernière annonce reste consultable.
    assert hass.states.get(_eid(hass, "sensor", "last_seen")).state != STATE_UNAVAILABLE


async def test_diagnostic_sensors_refresh_periodically(hass: HomeAssistant, setup, freezer) -> None:
    _, _, _, push = setup
    push(adv(power=False, rssi=-60), None)
    await hass.async_block_till_done()
    rssi = _eid(hass, "sensor", "rssi")
    first = hass.states.get(rssi).state

    push(adv(power=False, rssi=-82), None)  # même état : pas d'écriture immédiate
    await hass.async_block_till_done()
    assert hass.states.get(rssi).state == first

    freezer.tick(timedelta(seconds=31))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(rssi).state == "-82"


async def test_turn_on_confirmed(hass: HomeAssistant, setup) -> None:
    _, coordinator, transport, push = setup
    push(adv(power=False), None)
    await hass.async_block_till_done()
    transport.on_send = lambda payload: push(adv(power=True), None)

    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": _eid(hass, "switch", "power")}, blocking=True
    )
    assert len(transport.sent) == 1
    assert int.from_bytes(transport.sent[0][8:10], "little") == CMD_POWER
    assert coordinator.state.power


async def test_unconfirmed_command_raises(hass: HomeAssistant, setup) -> None:
    _, _, transport, push = setup
    push(adv(power=False), None)
    await hass.async_block_till_done()

    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            "switch", "turn_on", {"entity_id": _eid(hass, "switch", "power")}, blocking=True
        )
    assert err.value.translation_key == "not_confirmed"
    assert len(transport.sent) == 3  # trois émissions avant d'abandonner


async def test_out_of_range_raises_without_sending(hass: HomeAssistant, setup) -> None:
    _, coordinator, transport, _ = setup
    with pytest.raises(HomeAssistantError) as err:
        await coordinator.async_turn_on()
    assert err.value.translation_key == "out_of_range"
    assert transport.sent == []


async def test_commands_are_serialized(hass: HomeAssistant, setup) -> None:
    """Allumer puis choisir le niveau 3 tout de suite : les commandes ne se mélangent pas."""
    import asyncio

    _, coordinator, transport, push = setup
    push(adv(power=False, level=1, temperature=40), None)
    await hass.async_block_till_done()
    order: list[int] = []

    def apply(payload: bytes) -> None:
        cmd = int.from_bytes(payload[8:10], "little")
        order.append(cmd)
        current = coordinator.state
        if cmd == CMD_POWER:
            push(adv(power=True, level=current.level, temperature=current.temperature), None)
        elif cmd == CMD_TEMP:
            push(adv(power=True, level=3, temperature=60), None)

    transport.on_send = apply
    await asyncio.gather(coordinator.async_turn_on(), coordinator.async_set_level("3"))
    assert order == [CMD_POWER, CMD_TEMP]
    assert state_from_status(status_bytes(power=True, level=3, temperature=60)) == coordinator.state


async def test_last_seen_restored_after_restart(hass: HomeAssistant, fake_bluetooth) -> None:
    """La dernière annonce connue survit au redémarrage de Home Assistant."""
    from datetime import datetime

    from homeassistant.core import State
    from pytest_homeassistant_custom_component.common import mock_restore_cache_with_extra_data

    entity_id = "sensor.gilet_chauffant_last_advertisement"
    seen = datetime(2026, 12, 5, 20, 0, tzinfo=UTC)
    mock_restore_cache_with_extra_data(
        hass,
        [
            (
                State(entity_id, seen.isoformat()),
                {"native_value": {"__type": "<class 'datetime.datetime'>", "isoformat": seen.isoformat()}, "native_unit_of_measurement": None},
            )
        ],
    )
    er.async_get(hass).async_get_or_create(
        "sensor", DOMAIN, f"{ADDRESS}_last_seen", suggested_object_id="gilet_chauffant_last_advertisement"
    )
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS,
        data={"address": ADDRESS, "esphome_action": "esphome.gilet_chauffant_ble_send_adv"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == "2026-12-05T20:00:00+00:00"


async def test_heating_time_today(hass: HomeAssistant, setup, freezer) -> None:
    _, _, _, push = setup
    heat = _eid(hass, "sensor", "heat_today")
    assert hass.states.get(heat).state == "0.0"

    push(adv(power=True, level=2, temperature=50, timer_s=0, rssi=-60), None)
    await hass.async_block_till_done()
    for _ in range(5):
        freezer.tick(timedelta(seconds=60))
        push(adv(power=True, level=2, temperature=50, timer_s=0, rssi=-60), None)
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert float(hass.states.get(heat).state) == pytest.approx(5, abs=1.1)

    # Éteint : le compteur ne bouge plus.
    push(adv(power=False, level=2, temperature=50, timer_s=0, rssi=-60), None)
    await hass.async_block_till_done()
    before = float(hass.states.get(heat).state)
    freezer.tick(timedelta(minutes=3))
    push(adv(power=False, level=2, temperature=50, timer_s=0, rssi=-60), None)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert float(hass.states.get(heat).state) == pytest.approx(before, abs=0.1)


async def test_reconfigure_moves_entities_to_new_vest(hass: HomeAssistant, setup) -> None:
    entry, *_ = setup
    registry = er.async_get(hass)
    before = {e.entity_id for e in er.async_entries_for_config_entry(registry, entry.entry_id)}
    new = "AA:BB:CC:DD:EE:01"

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"address": "pas une adresse"}
    )
    assert result["errors"] == {"address": "invalid_address"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"address": "aa-bb-cc-dd-ee-01"}
    )
    await hass.async_block_till_done()

    assert result["reason"] == "reconfigure_successful"
    assert entry.unique_id == entry.data["address"] == new
    assert entry.runtime_data.address == new
    entities = er.async_entries_for_config_entry(registry, entry.entry_id)
    assert {e.entity_id for e in entities} == before
    assert all(e.unique_id.startswith(new) for e in entities)
    assert len(dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)) == 1
