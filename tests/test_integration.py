"""Tests de bout en bout : entités, disponibilité, commandes, repairs, transports."""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.components.climate import HVACAction, HVACMode
from homeassistant.config_entries import SOURCE_RECONFIGURE
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, State
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    mock_restore_cache_with_extra_data,
)

from custom_components.heating_vest.const import (
    CMD_POWER,
    CMD_STATUS_ERROR,
    CMD_STATUS_OK,
    CMD_STATUS_OUT_OF_RANGE,
    CMD_STATUS_TIMEOUT,
    CMD_TEMP,
    CMD_TIMER,
    DOMAIN,
    PRESET_HIGH,
    PRESET_LOW,
)
from custom_components.heating_vest.coordinator import state_from_status
from custom_components.heating_vest.repairs import esphome_action_issue_id
from custom_components.heating_vest.transport import EsphomeTransport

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
    entry, _, _, push = setup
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

    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert ADDRESS not in str(diag)
    assert diag["transport"] == "FakeTransport"
    assert diag["state"]["level"] == 3
    assert diag["battery"]["percent"] == 100


async def test_stale_startup_advertisement_stays_unavailable(
    hass: HomeAssistant, fake_bluetooth
) -> None:
    """Une annonce mise en cache plus vieille que UNAVAILABLE_AFTER ne met pas le gilet en ligne."""
    stale_time = time.monotonic() - 300
    stale_ad = adv(power=True, level=3, temperature=60, rssi=-65, time=stale_time)
    with patch(
        "custom_components.heating_vest.coordinator.bluetooth.async_last_service_info",
        return_value=stale_ad,
    ):
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="Gilet chauffant",
            unique_id=ADDRESS,
            data={"address": ADDRESS, "esphome_action": "esphome.gilet_chauffant_ble_send_adv"},
        )
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert not entry.runtime_data.available
    assert hass.states.get(_eid(hass, "switch", "power")).state == STATE_UNAVAILABLE
    assert hass.states.get(_eid(hass, "binary_sensor", "in_range")).state == "off"
    assert hass.states.get(_eid(hass, "sensor", "last_seen")).state != STATE_UNAVAILABLE


async def test_goes_unavailable_without_advertisements(hass: HomeAssistant, setup, freezer) -> None:
    _, coordinator, _, push = setup
    push(adv(power=False), None)
    await hass.async_block_till_done()
    power = _eid(hass, "switch", "power")
    assert hass.states.get(power).state == "off"

    # Le gilet s'éteint : plus aucune annonce depuis 2 min.
    coordinator.last_seen -= 120
    freezer.tick(timedelta(seconds=31))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(power).state == STATE_UNAVAILABLE
    assert hass.states.get(_eid(hass, "binary_sensor", "in_range")).state == "off"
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


async def test_turn_on_confirmed_and_command_status(hass: HomeAssistant, setup) -> None:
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
    assert hass.states.get(_eid(hass, "sensor", "last_command_status")).state == CMD_STATUS_OK


async def test_event_driven_confirmation_wakes_immediately(hass: HomeAssistant, setup) -> None:
    """La confirmation événementielle réveille la commande dès réception de l'annonce."""
    _, coordinator, transport, push = setup
    push(adv(power=False), None)
    await hass.async_block_till_done()

    loop = asyncio.get_running_loop()

    def delayed_confirm(_payload: bytes) -> None:
        loop.call_later(0.02, lambda: push(adv(power=True), None))

    transport.on_send = delayed_confirm
    with patch("custom_components.heating_vest.coordinator.CONFIRM_INTERVAL", 0.5):
        start = time.monotonic()
        await coordinator.async_turn_on()
        elapsed = time.monotonic() - start

    assert coordinator.state.power
    assert len(transport.sent) == 1
    assert elapsed < 0.3  # beaucoup plus rapide qu'un polling de 0,5 s


async def test_timer_reset_waits_for_target_duration(hass: HomeAssistant, setup) -> None:
    """Modifier une minuterie déjà active (30 -> 90 min) attend bien la convergence."""
    _, coordinator, transport, push = setup
    push(adv(power=True, timer_s=1800), None)  # 30 min déjà actif
    await hass.async_block_till_done()

    attempts = 0

    def confirm_on_second(_payload: bytes) -> None:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            # Toujours à 30 min : ne doit PAS confirmer 90 min
            push(adv(power=True, timer_s=1795), None)
        else:
            push(adv(power=True, timer_s=5395), None)

    transport.on_send = confirm_on_second
    await coordinator.async_set_timer(90)
    assert attempts == 2
    assert coordinator.state.timer_remaining == 5395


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
    assert hass.states.get(_eid(hass, "sensor", "last_command_status")).state == CMD_STATUS_TIMEOUT


async def test_out_of_range_raises_without_sending(hass: HomeAssistant, setup) -> None:
    _, coordinator, transport, _ = setup
    with pytest.raises(HomeAssistantError) as err:
        await coordinator.async_turn_on()
    assert err.value.translation_key == "out_of_range"
    assert transport.sent == []
    assert (
        hass.states.get(_eid(hass, "sensor", "last_command_status")).state
        == CMD_STATUS_OUT_OF_RANGE
    )


async def test_commands_are_serialized(hass: HomeAssistant, setup) -> None:
    """Allumer puis choisir le niveau 3 tout de suite : les commandes ne se mélangent pas."""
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


async def test_climate_entity(hass: HomeAssistant, setup) -> None:
    """Entité Climate : modes HVAC, température cible et préréglages."""
    _, coordinator, transport, push = setup
    climate_id = _eid(hass, "climate", "climate")
    push(adv(power=False, level=1, temperature=40), None)
    await hass.async_block_till_done()

    state = hass.states.get(climate_id)
    assert state.state == HVACMode.OFF
    assert state.attributes["hvac_action"] == HVACAction.OFF
    assert state.attributes["preset_mode"] == PRESET_LOW

    def apply(payload: bytes) -> None:
        cmd = int.from_bytes(payload[8:10], "little")
        val = int.from_bytes(payload[6:8], "little")
        cur = coordinator.state
        if cmd == CMD_POWER:
            push(adv(power=(val == 0x97), level=cur.level, temperature=cur.temperature), None)
        elif cmd == CMD_TEMP:
            lvl = {40: 1, 50: 2, 60: 3}[val]
            push(adv(power=True, level=lvl, temperature=val), None)

    transport.on_send = apply

    await hass.services.async_call(
        "climate",
        "set_temperature",
        {"entity_id": climate_id, "temperature": 60},
        blocking=True,
    )
    await hass.async_block_till_done()
    state = hass.states.get(climate_id)
    assert state.state == HVACMode.HEAT
    assert state.attributes["hvac_action"] == HVACAction.HEATING
    assert state.attributes["temperature"] == 60
    assert state.attributes["preset_mode"] == PRESET_HIGH

    await hass.services.async_call(
        "climate",
        "set_preset_mode",
        {"entity_id": climate_id, "preset_mode": PRESET_LOW},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert coordinator.state.level == 1

    await hass.services.async_call(
        "climate",
        "set_hvac_mode",
        {"entity_id": climate_id, "hvac_mode": HVACMode.OFF},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert not coordinator.state.power

    # Préréglage inconnu refusé proprement
    entity = hass.data["entity_components"]["climate"].get_entity(climate_id)
    with pytest.raises(ServiceValidationError):
        await entity.async_set_preset_mode("turbo")


async def test_boost_button(hass: HomeAssistant, setup) -> None:
    """Le bouton Boost allume le gilet à 60 °C (niveau 3) pendant 15 min."""
    _, coordinator, transport, push = setup
    push(adv(power=False, level=1, temperature=40, timer_s=0), None)
    await hass.async_block_till_done()

    def apply(payload: bytes) -> None:
        cmd = int.from_bytes(payload[8:10], "little")
        val = int.from_bytes(payload[6:8], "little")
        cur = coordinator.state
        if cmd == CMD_POWER:
            push(adv(power=True, level=cur.level, temperature=cur.temperature, timer_s=0), None)
        elif cmd == CMD_TEMP:
            push(adv(power=True, level=3, temperature=60, timer_s=cur.timer_remaining), None)
        elif cmd == CMD_TIMER:
            push(adv(power=True, level=cur.level, temperature=cur.temperature, timer_s=val), None)

    transport.on_send = apply
    await hass.services.async_call(
        "button", "press", {"entity_id": _eid(hass, "button", "boost")}, blocking=True
    )
    await hass.async_block_till_done()
    assert coordinator.state.power
    assert coordinator.state.level == 3
    assert coordinator.state.timer_remaining == 900


async def test_battery_sensor_and_reset_button(hass: HomeAssistant, setup, freezer) -> None:
    """Consommation estimée en Wh selon le niveau, puis réinitialisation à 100 %."""
    _, coordinator, _, push = setup
    battery_id = _eid(hass, "sensor", "battery")
    assert hass.states.get(battery_id).state == "100"

    push(adv(power=True, level=3, temperature=60), None)
    await hass.async_block_till_done()

    # 1 heure à niveau 3 (10 W) sur batterie 37 Wh -> ~73 % restants
    freezer.tick(timedelta(hours=1))
    coordinator.last_seen = time.monotonic()
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    state = hass.states.get(battery_id)
    assert int(state.state) == 73
    assert state.attributes["energy_used_wh"] == pytest.approx(10.0, abs=0.2)

    await hass.services.async_call(
        "button", "press", {"entity_id": _eid(hass, "button", "reset_battery")}, blocking=True
    )
    await hass.async_block_till_done()
    state = hass.states.get(battery_id)
    assert state.state == "100"
    assert state.attributes["energy_used_wh"] == 0.0


async def test_last_seen_restored_after_restart(hass: HomeAssistant, fake_bluetooth) -> None:
    """La dernière annonce connue survit au redémarrage de Home Assistant."""
    entity_id = "sensor.gilet_chauffant_last_advertisement"
    seen = datetime(2026, 12, 5, 20, 0, tzinfo=UTC)
    mock_restore_cache_with_extra_data(
        hass,
        [
            (
                State(entity_id, seen.isoformat()),
                {
                    "native_value": {
                        "__type": "<class 'datetime.datetime'>",
                        "isoformat": seen.isoformat(),
                    },
                    "native_unit_of_measurement": None,
                },
            )
        ],
    )
    er.async_get(hass).async_get_or_create(
        "sensor",
        DOMAIN,
        f"{ADDRESS}_last_seen",
        suggested_object_id="gilet_chauffant_last_advertisement",
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Gilet chauffant",
        unique_id=ADDRESS,
        data={"address": ADDRESS, "esphome_action": "esphome.gilet_chauffant_ble_send_adv"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == "2026-12-05T20:00:00+00:00"


async def test_heating_time_today_and_single_listener(hass: HomeAssistant, setup, freezer) -> None:
    _, coordinator, _, push = setup
    heat = _eid(hass, "sensor", "heat_today")
    state = hass.states.get(heat)
    assert state.state == "0.0"
    assert "date" in state.attributes

    # Vérifie que VestHeatTimeSensor ne s'enregistre qu'une seule fois sur le coordinateur
    heat_listeners = [
        cb
        for cb in coordinator._listeners
        if getattr(cb, "__self__", None) is not None
        and getattr(cb.__self__, "entity_id", None) == heat
    ]
    assert len(heat_listeners) == 1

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


async def test_reconfigure_same_mac_updates_action_and_name(
    hass: HomeAssistant, setup, monkeypatch
) -> None:
    """Reconfigurer en gardant la même MAC met à jour l'action ESPHome et le nom."""
    entry, *_ = setup
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    reload = AsyncMock(wraps=hass.config_entries.async_reload)
    monkeypatch.setattr(hass.config_entries, "async_reload", reload)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            "address": ADDRESS,
            "name": "Gilet Moto",
            "esphome_action": "esphome.nouveau_emetteur_send_adv",
        },
    )
    await hass.async_block_till_done()

    assert result["reason"] == "reconfigure_successful"
    assert reload.await_count == 1
    assert entry.unique_id == ADDRESS
    assert entry.title == "Gilet Moto"
    assert entry.data["esphome_action"] == "esphome.nouveau_emetteur_send_adv"
    assert entry.runtime_data.name == "Gilet Moto"


async def test_repair_issue_created_and_cleared(hass: HomeAssistant, setup, freezer) -> None:
    """Une alerte Repair est créée si l'action ESPHome manque, puis supprimée dès son retour."""
    entry, *_ = setup
    issue_reg = ir.async_get(hass)
    issue_id = esphome_action_issue_id(entry.entry_id)
    assert issue_reg.async_get_issue(DOMAIN, issue_id) is not None

    # L'action ESPHome devient disponible
    hass.services.async_register("esphome", "gilet_chauffant_ble_send_adv", lambda _call: None)
    freezer.tick(timedelta(seconds=31))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert issue_reg.async_get_issue(DOMAIN, issue_id) is None


async def test_esphome_transport_errors(hass: HomeAssistant, setup) -> None:
    """EsphomeTransport valide le format et lève action_missing si le service est absent."""
    _, coordinator, _, push = setup
    with pytest.raises(HomeAssistantError) as err:
        EsphomeTransport(hass, "sans_point")
    assert err.value.translation_key == "invalid_action"

    coordinator._transport = EsphomeTransport(hass, "esphome.absent_send_adv")
    push(adv(power=False), None)
    await hass.async_block_till_done()
    with pytest.raises(HomeAssistantError) as err:
        await coordinator.async_turn_on()
    assert err.value.translation_key == "action_missing"
    assert hass.states.get(_eid(hass, "sensor", "last_command_status")).state == CMD_STATUS_ERROR


async def test_bluez_advertiser_cleanup_on_unregister_error() -> None:
    """Un échec UnregisterAdvertisement sur un adaptateur n'empêche pas le nettoyage du reste."""
    from dbus_fast import MessageType

    from custom_components.heating_vest.advertiser import VestAdvertiser

    adv_obj = VestAdvertiser()
    fake_bus = MagicMock()
    fake_bus.connected = True
    unregistered: list[str] = []

    async def fake_call(msg):
        reply = MagicMock()
        reply.message_type = MessageType.METHOD_RETURN
        if msg.member == "GetManagedObjects":
            reply.body = [
                {
                    "/org/bluez/hci0": {"org.bluez.LEAdvertisingManager1": {}},
                    "/org/bluez/hci1": {"org.bluez.LEAdvertisingManager1": {}},
                }
            ]
        elif msg.member == "UnregisterAdvertisement":
            unregistered.append(msg.path)
            if msg.path == "/org/bluez/hci0":
                raise RuntimeError("hci0 gone")
        return reply

    fake_bus.call = AsyncMock(side_effect=fake_call)
    adv_obj._bus = fake_bus

    await adv_obj.send("0000180d-0000-1000-8000-00805f9b34fb", duration=0.01)
    assert unregistered == ["/org/bluez/hci0", "/org/bluez/hci1"]
    fake_bus.unexport.assert_called_once()
    adv_obj.close()
    fake_bus.disconnect.assert_called_once()


async def test_bluez_advertiser_close_guards_inflight_send() -> None:
    """close() pendant un send() attend la fin de la désinscription avant de déconnecter."""
    from dbus_fast import MessageType

    from custom_components.heating_vest.advertiser import VestAdvertiser

    adv_obj = VestAdvertiser()
    fake_bus = MagicMock()
    fake_bus.connected = True
    events: list[str] = []

    async def fake_call(msg):
        reply = MagicMock()
        reply.message_type = MessageType.METHOD_RETURN
        if msg.member == "GetManagedObjects":
            reply.body = [{"/org/bluez/hci0": {"org.bluez.LEAdvertisingManager1": {}}}]
        elif msg.member == "RegisterAdvertisement":
            events.append("register")
        elif msg.member == "UnregisterAdvertisement":
            events.append("unregister")
        return reply

    fake_bus.call = AsyncMock(side_effect=fake_call)
    fake_bus.unexport = MagicMock(side_effect=lambda *_: events.append("unexport"))
    fake_bus.disconnect = MagicMock(side_effect=lambda: events.append("disconnect"))
    adv_obj._bus = fake_bus

    task = asyncio.create_task(adv_obj.send("0000180d-0000-1000-8000-00805f9b34fb", duration=0.05))
    await asyncio.sleep(0.01)
    adv_obj.close()
    assert "disconnect" not in events  # pas de déconnexion pendant send()
    await task
    assert events == ["register", "unregister", "unexport", "disconnect"]
