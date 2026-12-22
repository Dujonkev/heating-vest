"""Tests du protocole et des helpers purs (décodage, batterie, minuit, minuterie)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

import pytest

from custom_components.heating_vest.const import CMD_POWER, POWER_ON
from custom_components.heating_vest.coordinator import parse_status, state_from_status
from custom_components.heating_vest.helpers import (
    autonomy_minutes,
    VestState,
    accumulate_daily_heating,
    compute_battery_percent,
    default_vest_name,
    estimate_energy_wh,
    is_timer_confirmed,
    temperature_to_level,
)
from custom_components.heating_vest.transport import (
    build_adv_data,
    build_payload,
    payload_to_uuid,
)

from .conftest import ADDRESS, FakeServiceInfo, raw_adv, status_bytes


def test_decode_status_from_raw_advertisement() -> None:
    info = FakeServiceInfo(
        raw=raw_adv(status_bytes(power=True, level=3, temperature=60, timer_s=1800))
    )
    state = state_from_status(parse_status(info))
    assert state.power and state.level == 3 and state.temperature == 60
    assert state.timer_active and state.timer_remaining == 1800
    assert state.remaining_minutes == 30.0


def test_decode_status_from_service_uuids_fallback() -> None:
    status = status_bytes(power=False, level=1, temperature=40)
    info = FakeServiceInfo(
        raw=None,
        service_uuids=[
            "0000fff0-0000-1000-8000-00805f9b34fb",
            str(uuid.UUID(bytes=status[::-1])),
        ],
    )
    state = state_from_status(parse_status(info))
    assert not state.power and state.level == 1 and not state.timer_active


def test_unrelated_advertisement_is_ignored() -> None:
    assert parse_status(FakeServiceInfo(raw=bytes([0x02, 0x01, 0x06]))) is None


def test_build_command_payload() -> None:
    payload = build_payload(ADDRESS, POWER_ON, CMD_POWER, 0x1234)
    assert payload.hex() == "c0cd5a3b67ed" + "9700" + "0300" + "3412" + "0100" + "efbc"
    adv = build_adv_data(payload)
    assert adv[:7] == bytes([0x04, 0x09]) + b"TSE" + bytes([0x11, 0x07])
    assert len(adv) == 23
    assert uuid.UUID(payload_to_uuid(payload)).bytes == payload[::-1]


def test_default_vest_name() -> None:
    assert default_vest_name("ed-67-3b-5a-cd-c0") == "Heating Vest CD:C0"
    assert default_vest_name("AA:BB:CC:DD:EE:01") == "Heating Vest EE:01"
    assert default_vest_name("invalid") == "Heating Vest"


def test_is_timer_confirmed() -> None:
    state_30 = VestState(power=True, timer_active=True, timer_remaining=1800)
    assert is_timer_confirmed(state_30, 30)
    assert not is_timer_confirmed(state_30, 90)
    assert not is_timer_confirmed(state_30, 0)

    state_90 = VestState(power=True, timer_active=True, timer_remaining=5350)
    assert is_timer_confirmed(state_90, 90)

    state_off = VestState(power=True, timer_active=False, timer_remaining=0)
    assert is_timer_confirmed(state_off, 0)
    assert not is_timer_confirmed(state_off, 15)


def test_temperature_to_level() -> None:
    assert temperature_to_level(40) == "1"
    assert temperature_to_level(45) == "1"
    assert temperature_to_level(50) == "2"
    assert temperature_to_level(55) == "2"
    assert temperature_to_level(60) == "3"


def test_accumulate_daily_heating_midnight_rollover() -> None:
    day1 = date(2026, 12, 20)
    t_before = datetime(2026, 12, 20, 23, 59, 10, tzinfo=UTC)
    t_after = datetime(2026, 12, 21, 0, 0, 20, tzinfo=UTC)

    # Chauffe en cours pendant le passage à minuit : les 20 s après minuit sont conservées
    secs, new_day = accumulate_daily_heating(300.0, day1, t_before, t_after, was_heating=True)
    assert new_day == date(2026, 12, 21)
    assert secs == pytest.approx(20.0)

    # Éteint pendant le passage à minuit : remise à zéro propre
    secs_off, new_day_off = accumulate_daily_heating(
        300.0, day1, t_before, t_after, was_heating=False
    )
    assert new_day_off == date(2026, 12, 21)
    assert secs_off == 0.0

    # Même jour : cumul normal
    t_same = datetime(2026, 12, 20, 23, 59, 50, tzinfo=UTC)
    secs_same, same_day = accumulate_daily_heating(300.0, day1, t_before, t_same, was_heating=True)
    assert same_day == day1
    assert secs_same == pytest.approx(340.0)


def test_battery_energy_estimation() -> None:
    assert estimate_energy_wh(1, 3600) == pytest.approx(5.0)
    assert estimate_energy_wh(2, 3600) == pytest.approx(7.5)
    assert estimate_energy_wh(3, 3600) == pytest.approx(10.0)
    assert estimate_energy_wh(99, 3600) == pytest.approx(7.5)
    assert estimate_energy_wh(3, 0) == 0.0

    assert compute_battery_percent(0.0, 37.0) == 100
    assert compute_battery_percent(10.0, 37.0) == 73
    assert compute_battery_percent(37.0, 37.0) == 0
    assert compute_battery_percent(50.0, 37.0) == 0
    assert compute_battery_percent(0.0, 0.0) == 0


def test_autonomy_minutes() -> None:
    full = autonomy_minutes(0, 40, 1)
    assert full > autonomy_minutes(0, 40, 3) > 0
    assert autonomy_minutes(20, 40, 1) == pytest.approx(full / 2, abs=1)
    assert autonomy_minutes(50, 40, 2) == 0
