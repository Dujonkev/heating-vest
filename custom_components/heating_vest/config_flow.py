"""Configuration du gilet chauffant."""
from __future__ import annotations

import re
from typing import Any

import voluptuous as vol
from homeassistant.components.bluetooth import (
    BluetoothServiceInfoBleak,
    async_discovered_service_info,
)
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import CONF_ADDRESS, CONF_SERVICE, DEFAULT_SERVICE, DOMAIN

_MAC = re.compile(r"^[0-9A-F]{2}(:[0-9A-F]{2}){5}$")
_ACTION = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")


def _action_error(action: str) -> str | None:
    """Vide = adaptateur local ; sinon « domaine.action » en minuscules."""
    if action and not _ACTION.match(action):
        return "invalid_action"
    return None


def _service_schema(default: str) -> dict:
    return {vol.Optional(CONF_SERVICE, default=default): str}


@callback
def _move_registry(hass: HomeAssistant, entry: ConfigEntry, old: str, new: str) -> None:
    """Rattache l'appareil et les entités à la nouvelle adresse (noms et historique gardés)."""
    devices = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(devices, entry.entry_id):
        if (DOMAIN, old) in device.identifiers:
            devices.async_update_device(
                device.id,
                new_identifiers={(DOMAIN, new)},
                new_connections={(dr.CONNECTION_BLUETOOTH, new)},
            )
    entities = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(entities, entry.entry_id):
        if entity.unique_id.startswith(f"{old}_"):
            entities.async_update_entity(
                entity.entity_id, new_unique_id=new + entity.unique_id.removeprefix(old)
            )


class VestConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._discovery: BluetoothServiceInfoBleak | None = None

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return VestOptionsFlow()

    async def async_step_bluetooth(self, discovery_info: BluetoothServiceInfoBleak) -> ConfigFlowResult:
        await self.async_set_unique_id(discovery_info.address.upper())
        self._abort_if_unique_id_configured()
        self._discovery = discovery_info
        self.context["title_placeholders"] = {"name": discovery_info.address}
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        assert self._discovery
        errors: dict[str, str] = {}
        action = DEFAULT_SERVICE
        if user_input is not None:
            action = user_input.get(CONF_SERVICE, "").strip()
            if error := _action_error(action):
                errors[CONF_SERVICE] = error
            else:
                return self.async_create_entry(
                    title="Gilet chauffant",
                    data={
                        CONF_ADDRESS: self._discovery.address.upper(),
                        CONF_SERVICE: action,
                    },
                )
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema(_service_schema(action)),
            description_placeholders={"address": self._discovery.address},
            errors=errors,
        )

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        action = DEFAULT_SERVICE
        default = ""
        if user_input is not None:
            address = user_input[CONF_ADDRESS].strip().upper().replace("-", ":")
            action = user_input.get(CONF_SERVICE, "").strip()
            default = address
            if not _MAC.match(address):
                errors[CONF_ADDRESS] = "invalid_address"
            elif error := _action_error(action):
                errors[CONF_SERVICE] = error
            else:
                await self.async_set_unique_id(address)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title="Gilet chauffant",
                    data={CONF_ADDRESS: address, CONF_SERVICE: action},
                )
        else:
            found = [
                i.address
                for i in async_discovered_service_info(self.hass, connectable=False)
                if (i.name or "").lower().startswith("ves")
            ]
            default = found[0] if found else ""
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {vol.Required(CONF_ADDRESS, default=default): str, **_service_schema(action)}
            ),
            errors=errors,
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Remplacer le gilet ou corriger son adresse, sans perdre ses entités."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        address = entry.data[CONF_ADDRESS]
        if user_input is not None:
            address = user_input[CONF_ADDRESS].strip().upper().replace("-", ":")
            if not _MAC.match(address):
                errors[CONF_ADDRESS] = "invalid_address"
            else:
                await self.async_set_unique_id(address)
                self._abort_if_unique_id_configured()
                _move_registry(self.hass, entry, entry.data[CONF_ADDRESS], address)
                listening = bool(entry.update_listeners)
                self.hass.config_entries.async_update_entry(
                    entry, unique_id=address, data={**entry.data, CONF_ADDRESS: address}
                )
                if not listening:  # entrée en erreur : personne n'écoute la mise à jour
                    self.hass.config_entries.async_schedule_reload(entry.entry_id)
                return self.async_abort(reason="reconfigure_successful")
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema({vol.Required(CONF_ADDRESS, default=address): str}),
            errors=errors,
        )


class VestOptionsFlow(OptionsFlow):
    """Permet de changer l'action ESPHome utilisée pour émettre."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            current = user_input.get(CONF_SERVICE, "").strip()
            if error := _action_error(current):
                errors[CONF_SERVICE] = error
            else:
                return self.async_create_entry(data={CONF_SERVICE: current})
        else:
            current = self.config_entry.options.get(
                CONF_SERVICE, self.config_entry.data.get(CONF_SERVICE, DEFAULT_SERVICE)
            )
        return self.async_show_form(
            step_id="init", data_schema=vol.Schema(_service_schema(current)), errors=errors
        )
