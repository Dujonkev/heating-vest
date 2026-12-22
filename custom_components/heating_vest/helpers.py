"""Fonctions pures (protocole, batterie, suivi quotidien) sans dépendance HA."""

from __future__ import annotations

import struct
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime

from .const import (
    DEFAULT_HEATING_WATTS,
    LEVEL_POWER_WATTS,
    STATUS_PREFIX,
    TIMER_CONFIRM_TOLERANCE_MIN,
)


@dataclass
class VestState:
    """État décodé du gilet chauffant."""

    power: bool = False
    level: int = 0
    temperature: int = 0
    timer_active: bool = False
    timer_remaining: int = 0  # secondes

    @property
    def remaining_minutes(self) -> float:
        """Temps restant en minutes."""
        return self.timer_remaining / 60


def default_vest_name(address: str) -> str:
    """Construit un nom par défaut distinctif par gilet (4 derniers octets hex)."""
    cleaned = address.strip().upper().replace("-", ":")
    parts = cleaned.split(":")
    if len(parts) == 6 and all(len(p) == 2 for p in parts):
        return f"Heating Vest {parts[-2]}:{parts[-1]}"
    return "Heating Vest"


def build_payload(address: str, value: int, cmd: int, seq: int) -> bytes:
    """Octets little-endian de l'UUID de commande."""
    mac_le = bytes.fromhex(address.replace(":", ""))[::-1]
    return mac_le + struct.pack("<HHHH", value & 0xFFFF, cmd, seq & 0xFFFF, 1) + b"\xef\xbc"


def build_adv_data(payload: bytes) -> bytes:
    """Annonce brute identique à celle de l'appli : nom « TSE » + liste d'UUID 128 bits."""
    return bytes([0x04, 0x09]) + b"TSE" + bytes([0x11, 0x07]) + payload


def payload_to_uuid(payload: bytes) -> str:
    """Convertit un payload little-endian en chaîne UUID 128 bits."""
    return str(uuid.UUID(bytes=payload[::-1]))


def status_from_raw(raw: bytes | None) -> bytes | None:
    """Cherche la liste d'UUID 128 bits (type 0x06/0x07) dans l'annonce brute."""
    if not raw:
        return None
    i = 0
    while i + 1 < len(raw):
        length = raw[i]
        if length == 0:
            break
        ad_type = raw[i + 1]
        data = raw[i + 2 : i + 1 + length]
        if ad_type in (0x06, 0x07):
            for j in range(0, len(data) - 15, 16):
                chunk = data[j : j + 16]
                if chunk.startswith(STATUS_PREFIX):
                    return chunk
        i += 1 + length
    return None


def parse_status_data(raw: bytes | None, service_uuids: Iterable[str]) -> bytes | None:
    """Extrait les 16 octets d'état depuis l'annonce brute ou les UUID de service."""
    status = status_from_raw(raw)
    if status is not None:
        return status
    # Repli : HA cumule les UUID, on prend le dernier qui correspond
    for value in reversed(list(service_uuids)):
        try:
            le = uuid.UUID(value).bytes[::-1]
        except ValueError:
            continue
        if le.startswith(STATUS_PREFIX):
            return le
    return None


def state_from_status(status: bytes) -> VestState:
    """Décode les 16 octets d'état diffusés par le gilet."""
    timer_active = status[10] == 1
    return VestState(
        power=status[11] == 1,
        level=status[13],
        temperature=status[14],
        timer_active=timer_active,
        timer_remaining=int.from_bytes(status[8:10], "little") if timer_active else 0,
    )


def is_timer_confirmed(state: VestState, target_minutes: int) -> bool:
    """Vérifie que la minuterie du gilet a convergé vers la durée demandée."""
    if target_minutes <= 0:
        return not state.timer_active
    return (
        state.timer_active
        and abs(state.remaining_minutes - target_minutes) <= TIMER_CONFIRM_TOLERANCE_MIN
    )


def temperature_to_level(temperature: float) -> str:
    """Associe une température cible au niveau de chauffe le plus proche (1/2/3)."""
    if temperature <= 45:
        return "1"
    if temperature <= 55:
        return "2"
    return "3"


def accumulate_daily_heating(
    current_seconds: float,
    current_day: date,
    last_ts: datetime | None,
    now: datetime,
    was_heating: bool,
) -> tuple[float, date]:
    """Cumule le temps de chauffe journalier en gérant proprement le passage à minuit."""
    if now.date() == current_day:
        if last_ts is not None and was_heating:
            current_seconds += max(0.0, (now - last_ts).total_seconds())
        return current_seconds, current_day

    # Passage à un nouveau jour : on ne garde que les secondes écoulées après minuit
    if last_ts is not None and was_heating:
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        start = max(last_ts, midnight)
        post_midnight = max(0.0, (now - start).total_seconds())
        return post_midnight, now.date()
    return 0.0, now.date()


def estimate_energy_wh(level: int, elapsed_seconds: float) -> float:
    """Estime l'énergie consommée (Wh) pour un niveau de chauffe donné."""
    if elapsed_seconds <= 0:
        return 0.0
    watts = LEVEL_POWER_WATTS.get(level, DEFAULT_HEATING_WATTS)
    return watts * (elapsed_seconds / 3600.0)


def autonomy_minutes(used_wh: float, capacity_wh: float, level: int) -> int:
    """Minutes de chauffe restantes estimées à ce niveau."""
    remaining = max(0.0, capacity_wh - max(0.0, used_wh))
    watts = LEVEL_POWER_WATTS.get(level, DEFAULT_HEATING_WATTS)
    return round(remaining / watts * 60)


def compute_battery_percent(used_wh: float, capacity_wh: float) -> int:
    """Calcule le pourcentage estimé de batterie restante (0..100)."""
    if capacity_wh <= 0:
        return 0
    remaining_ratio = 1.0 - (max(0.0, used_wh) / capacity_wh)
    return max(0, min(100, round(remaining_ratio * 100)))
