"""Envoi des commandes au gilet (annonce BLE diffusée).

Par défaut via une action ESPHome (ESP32 dédié, voir esphome/gilet-chauffant-ble.yaml).
Si aucune action n'est configurée, repli sur l'adaptateur BlueZ local (expérimental).
"""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from .const import ADV_DURATION_MS, DOMAIN
from .helpers import build_adv_data, build_payload, payload_to_uuid

__all__ = [
    "BluezTransport",
    "EsphomeTransport",
    "build_adv_data",
    "build_payload",
    "payload_to_uuid",
]


class EsphomeTransport:
    """Demande à un ESP32 sous ESPHome de diffuser l'annonce."""

    def __init__(self, hass: HomeAssistant, action: str) -> None:
        domain, _, service = action.partition(".")
        if not domain or not service:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="invalid_action",
                translation_placeholders={"action": action},
            )
        self.hass = hass
        self.domain = domain
        self.service = service

    @property
    def action(self) -> str:
        """Action complète au format domaine.service."""
        return f"{self.domain}.{self.service}"

    async def send(self, payload: bytes) -> None:
        if not self.hass.services.has_service(self.domain, self.service):
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="action_missing",
                translation_placeholders={"action": self.action},
            )
        await self.hass.services.async_call(
            self.domain,
            self.service,
            {"data": build_adv_data(payload).hex(), "duration_ms": ADV_DURATION_MS},
            blocking=True,
        )

    def close(self) -> None:
        return None


class BluezTransport:
    """Repli expérimental : émission via l'adaptateur Bluetooth local (BlueZ)."""

    def __init__(self) -> None:
        from .advertiser import (
            VestAdvertiser,  # import tardif : dbus uniquement si utilisé
        )

        self._adv = VestAdvertiser()

    async def send(self, payload: bytes) -> None:
        await self._adv.send(payload_to_uuid(payload), duration=ADV_DURATION_MS / 1000)

    def close(self) -> None:
        self._adv.close()
