"""État et commandes du gilet chauffant."""

from __future__ import annotations

import asyncio
import logging
import random
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components import bluetooth
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .const import (
    BOOST_LEVEL,
    BOOST_MINUTES,
    CMD_POWER,
    CMD_STATUS_ERROR,
    CMD_STATUS_OK,
    CMD_STATUS_OUT_OF_RANGE,
    CMD_STATUS_TIMEOUT,
    CMD_TEMP,
    CMD_TIMER,
    COMMAND_ATTEMPTS,
    CONFIRM_CHECKS,
    CONFIRM_INTERVAL,
    DEFAULT_BATTERY_CAPACITY_WH,
    DEFAULT_HEATING_WATTS,
    DIAGNOSTIC_INTERVAL,
    DOMAIN,
    LEVEL_POWER_WATTS,
    LEVEL_TEMPS,
    POWER_OFF,
    POWER_ON,
    UNAVAILABLE_AFTER,
)
from .helpers import (
    VestState,
    compute_battery_percent,
    default_vest_name,
    estimate_energy_wh,
    is_timer_confirmed,
    parse_status_data,
    state_from_status,
    status_from_raw,
)
from .repairs import async_check_esphome_action_issue, async_delete_esphome_action_issue
from .transport import BluezTransport, EsphomeTransport, build_payload

_LOGGER = logging.getLogger(__name__)

# Ré-exports conservés pour compatibilité ascendante
_status_from_raw = status_from_raw

__all__ = [
    "VestCoordinator",
    "VestState",
    "_status_from_raw",
    "parse_status",
    "state_from_status",
]


def parse_status(service_info: bluetooth.BluetoothServiceInfoBleak) -> bytes | None:
    """Extrait les 16 octets d'état depuis un BluetoothServiceInfoBleak."""
    return parse_status_data(
        getattr(service_info, "raw", None),
        getattr(service_info, "service_uuids", ()),
    )


class VestCoordinator:
    """Écoute les annonces du gilet et lui envoie des commandes."""

    def __init__(
        self,
        hass: HomeAssistant,
        address: str,
        action: str | None,
        *,
        name: str | None = None,
        entry_id: str | None = None,
        battery_capacity_wh: float = DEFAULT_BATTERY_CAPACITY_WH,
    ) -> None:
        self.hass = hass
        self.address = address.upper()
        self.name = (name or "").strip() or default_vest_name(self.address)
        self.entry_id = entry_id
        self._action = action
        self.state = VestState()
        self.last_seen: float = 0.0  # time.monotonic() de la dernière annonce
        self.last_seen_at: datetime | None = None
        self.rssi: int | None = None
        self.last_command_status: str | None = None
        self.battery_capacity_wh: float = float(battery_capacity_wh)
        self._battery_used_wh: float = 0.0
        self._battery_last_ts: datetime | None = None
        self._battery_restored: bool = False
        self._was_available = False
        self._seq = random.randint(0x100, 0x7FFF)
        self._transport = EsphomeTransport(hass, action) if action else BluezTransport()
        self._command_lock = asyncio.Lock()
        self._state_event = asyncio.Event()
        self._listeners: list[Callable[[], None]] = []
        self._diag_listeners: list[Callable[[], None]] = []
        self._unsubs: list[CALLBACK_TYPE] = []

    @property
    def available(self) -> bool:
        return self.last_seen > 0 and time.monotonic() - self.last_seen < UNAVAILABLE_AFTER

    @property
    def transport_name(self) -> str:
        """Nom public du transport utilisé pour l'émission."""
        return type(self._transport).__name__

    @property
    def transport_info(self) -> dict[str, Any]:
        """Informations publiques sur le transport d'émission."""
        info: dict[str, Any] = {"type": self.transport_name}
        if self._action:
            info["action"] = self._action
        return info

    @property
    def battery_used_wh(self) -> float:
        """Énergie estimée consommée depuis la dernière recharge (Wh)."""
        return self._battery_used_wh

    @property
    def battery_percent(self) -> int:
        """Pourcentage estimé de batterie restante sur la power bank."""
        return compute_battery_percent(self._battery_used_wh, self.battery_capacity_wh)

    @property
    def estimated_power_watts(self) -> float:
        """Puissance instantanée estimée (W) selon le niveau de chauffe actif."""
        if not (self.available and self.state.power):
            return 0.0
        return LEVEL_POWER_WATTS.get(self.state.level, DEFAULT_HEATING_WATTS)

    # -- Cycle de vie ---------------------------------------------------------

    @callback
    def async_start(self) -> None:
        self._unsubs.append(
            bluetooth.async_register_callback(
                self.hass,
                self._async_on_advertisement,
                bluetooth.BluetoothCallbackMatcher(address=self.address, connectable=False),
                bluetooth.BluetoothScanningMode.PASSIVE,
            )
        )
        # Sans annonce, rien ne réveille les entités : on vérifie donc
        # régulièrement la disponibilité (et on rafraîchit les diagnostics).
        self._unsubs.append(
            async_track_time_interval(
                self.hass, self._async_periodic, timedelta(seconds=DIAGNOSTIC_INTERVAL)
            )
        )
        if self.entry_id is not None:
            if self.hass.is_running:
                async_check_esphome_action_issue(self.hass, self.entry_id, self._action)
            else:

                @callback
                def _on_started(_event: Event) -> None:
                    if self.entry_id is not None:
                        async_check_esphome_action_issue(self.hass, self.entry_id, self._action)

                self._unsubs.append(
                    self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _on_started)
                )

        last = bluetooth.async_last_service_info(self.hass, self.address, connectable=False)
        if last is not None:
            self._async_on_advertisement(last, bluetooth.BluetoothChange.ADVERTISEMENT)

    @callback
    def async_stop(self) -> None:
        self._update_battery()
        while self._unsubs:
            self._unsubs.pop()()
        self._transport.close()

    # -- Abonnements des entités ----------------------------------------------

    @callback
    def async_add_listener(
        self, update: Callable[[], None], *, diagnostic: bool = False
    ) -> Callable[[], None]:
        """Entités d'état : notifiées à chaque changement d'état.

        Entités de diagnostic (RSSI, dernière annonce) : notifiées toutes les
        DIAGNOSTIC_INTERVAL secondes, le gilet annonçant plusieurs fois par
        seconde.
        """
        target = self._diag_listeners if diagnostic else self._listeners
        target.append(update)

        def _remove() -> None:
            if update in target:
                target.remove(update)

        return _remove

    @callback
    def _notify(self, listeners: list[Callable[[], None]]) -> None:
        for update in list(listeners):
            update()

    @callback
    def _update_battery(self, now: datetime | None = None) -> None:
        current = dt_util.utcnow() if now is None else now
        if self._battery_last_ts is not None and self._was_available and self.state.power:
            elapsed = max(0.0, (current - self._battery_last_ts).total_seconds())
            self._battery_used_wh += estimate_energy_wh(self.state.level, elapsed)
        self._battery_last_ts = current

    @callback
    def restore_battery_used_wh(self, used_wh: float) -> None:
        """Restaure la consommation Wh enregistrée avant un redémarrage."""
        if not self._battery_restored and used_wh >= 0:
            self._battery_restored = True
            self._battery_used_wh += used_wh

    @callback
    def async_reset_battery(self) -> None:
        """Réinitialise le suivi batterie (power bank rechargée à 100 %)."""
        self._battery_used_wh = 0.0
        self._battery_last_ts = dt_util.utcnow()
        self._battery_restored = True
        self._notify(self._listeners)
        self._notify(self._diag_listeners)

    @callback
    def _set_command_status(self, status: str) -> None:
        self.last_command_status = status
        self._notify(self._diag_listeners)

    @callback
    def _async_periodic(self, _now: datetime | None = None) -> None:
        # Home Assistant ne rappelle _async_on_advertisement que lorsque le
        # contenu de l'annonce change : un gilet allumé dont l'état ne bouge pas
        # n'appelle donc plus rien. Son historique est en revanche mis à jour à
        # chaque annonce : on y relit l'heure de la dernière annonce reçue.
        last = bluetooth.async_last_service_info(self.hass, self.address, connectable=False)
        if last is not None and parse_status(last) is not None:
            seen = getattr(last, "time", None)
            # last_seen_at None : première annonce lue, même si son horodatage
            # monotone est très ancien (machine démarrée depuis peu).
            if isinstance(seen, (int, float)) and (
                self.last_seen_at is None or seen > self.last_seen
            ):
                self.last_seen = float(seen)
                self.last_seen_at = dt_util.utcnow() - timedelta(
                    seconds=max(0.0, time.monotonic() - seen)
                )
                self.rssi = getattr(last, "rssi", self.rssi)
        self._update_battery()
        if self.entry_id is not None and self.hass.is_running:
            async_check_esphome_action_issue(self.hass, self.entry_id, self._action)
        available = self.available
        if available != self._was_available:
            self._was_available = available
            _LOGGER.debug(
                "Gilet %s %s", self.address, "de nouveau visible" if available else "hors de portée"
            )
            self._notify(self._listeners)
        self._notify(self._diag_listeners)

    @callback
    def _async_on_advertisement(
        self,
        service_info: bluetooth.BluetoothServiceInfoBleak,
        change: bluetooth.BluetoothChange,
    ) -> None:
        status = parse_status(service_info)
        if status is None:
            return

        now_mono = time.monotonic()
        seen = getattr(service_info, "time", None)
        if isinstance(seen, (int, float)):
            if self.last_seen_at is not None and seen < self.last_seen:
                return
            age = max(0.0, now_mono - seen)
            self.last_seen = float(seen)
            self.last_seen_at = dt_util.utcnow() - timedelta(seconds=age)
        else:
            self.last_seen = now_mono
            self.last_seen_at = dt_util.utcnow()

        self.rssi = getattr(service_info, "rssi", None)
        new_state = state_from_status(status)

        # Une annonce mise en cache au démarrage peut être plus vieille que
        # UNAVAILABLE_AFTER : ne pas marquer faussement le gilet en ligne.
        if not self.available:
            self.state = new_state
            return

        self._update_battery()
        state_changed = new_state != self.state
        self.state = new_state
        was_available = self._was_available
        self._was_available = True
        self._state_event.set()
        # N'écrit l'état dans HA que s'il a changé (le gilet annonce plusieurs fois par seconde)
        if not state_changed and was_available:
            return
        self._notify(self._listeners)

    # -- Commandes ------------------------------------------------------------

    async def _send(self, value: int, cmd: int, done: Callable[[VestState], bool]) -> None:
        """Diffuse la commande et la répète tant que le gilet ne l'a pas appliquée.

        Les commandes sont envoyées une par une : sans verrou, les répétitions
        de deux commandes rapprochées (ex. allumer puis niveau 3) se mêlent.
        """
        async with self._command_lock:
            if not self.available:
                self._set_command_status(CMD_STATUS_OUT_OF_RANGE)
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="out_of_range",
                )
            confirm_timeout = CONFIRM_CHECKS * CONFIRM_INTERVAL
            for attempt in range(1, COMMAND_ATTEMPTS + 1):
                self._seq = (self._seq + 1) & 0xFFFF or 1
                payload = build_payload(self.address, value, cmd, self._seq)
                _LOGGER.debug(
                    "Commande gilet %s (essai %s) : %s", self.address, attempt, payload.hex()
                )
                self._state_event.clear()
                try:
                    await self._transport.send(payload)
                except HomeAssistantError as err:
                    if err.translation_key == "action_missing" and self.entry_id is not None:
                        async_check_esphome_action_issue(self.hass, self.entry_id, self._action)
                    self._set_command_status(CMD_STATUS_ERROR)
                    raise
                except Exception:
                    self._set_command_status(CMD_STATUS_ERROR)
                    raise

                if self.entry_id is not None and self._action:
                    async_delete_esphome_action_issue(self.hass, self.entry_id)

                deadline = time.monotonic() + confirm_timeout
                while True:
                    if done(self.state):
                        self._set_command_status(CMD_STATUS_OK)
                        return
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    self._state_event.clear()
                    if done(self.state):
                        self._set_command_status(CMD_STATUS_OK)
                        return
                    try:
                        await asyncio.wait_for(self._state_event.wait(), timeout=remaining)
                    except TimeoutError:
                        break

            self._set_command_status(CMD_STATUS_TIMEOUT)
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="not_confirmed",
            )

    async def async_turn_on(self) -> None:
        await self._send(POWER_ON, CMD_POWER, lambda s: s.power)

    async def async_turn_off(self) -> None:
        await self._send(POWER_OFF, CMD_POWER, lambda s: not s.power)

    async def async_set_level(self, level: str) -> None:
        await self._send(LEVEL_TEMPS[level], CMD_TEMP, lambda s: s.power and s.level == int(level))

    async def async_set_timer(self, minutes: int) -> None:
        target = int(minutes)
        await self._send(target * 60, CMD_TIMER, lambda s: is_timer_confirmed(s, target))

    async def async_boost(self) -> None:
        """Lance un préchauffage rapide : 60 °C (niveau 3) pendant 15 minutes."""
        if not self.state.power:
            await self.async_turn_on()
        await self.async_set_level(BOOST_LEVEL)
        await self.async_set_timer(BOOST_MINUTES)
