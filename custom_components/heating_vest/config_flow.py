"""Configuration du gilet chauffant."""

from __future__ import annotations

from collections.abc import Mapping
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

from .const import (
    CONF_ADDRESS,
    CONF_BATTERY_CAPACITY,
    CONF_NAME,
    CONF_SERVICE,
    DEFAULT_BATTERY_CAPACITY_WH,
    DEFAULT_SERVICE,
    DOMAIN,
    MAX_BATTERY_CAPACITY_WH,
    MIN_BATTERY_CAPACITY_WH,
)
from .helpers import default_vest_name

_MAC = re.compile(r"^[0-9A-F]{2}(:[0-9A-F]{2}){5}$")
_ACTION = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")


def _action_error(action: str) -> str | None:
    """Vide = adaptateur local ; sinon « domaine.action » en minuscules."""
    if action and not _ACTION.match(action):
        return "invalid_action"
    return None


def _service_schema(default: str) -> dict[Any, Any]:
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

    @callback
    def _async_save_and_abort(
        self,
        entry: ConfigEntry,
        reason: str = "reconfigure_successful",
        *,
        data_updates: Mapping[str, Any] | None = None,
        **changes: Any,
    ) -> ConfigFlowResult:
        """Enregistre les réglages, recharge une seule fois et termine.

        L'écouteur de mise à jour recharge déjà l'intégration : on ne le fait nous-mêmes
        que s'il n'est pas là (entrée en erreur) ou si rien n'a changé.
        """
        if data_updates is not None:
            changes["data"] = {**entry.data, **data_updates}
        listening = bool(entry.update_listeners)
        changed = self.hass.config_entries.async_update_entry(entry, **changes)
        if not (changed and listening):
            self.hass.config_entries.async_schedule_reload(entry.entry_id)
        return self.async_abort(reason=reason)

    def __init__(self) -> None:
        self._discovery: BluetoothServiceInfoBleak | None = None

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return VestOptionsFlow()

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        await self.async_set_unique_id(discovery_info.address.upper())
        self._abort_if_unique_id_configured()
        self._discovery = discovery_info
        self.context["title_placeholders"] = {"name": discovery_info.address}
        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._discovery
        address = self._discovery.address.upper()
        errors: dict[str, str] = {}
        action = DEFAULT_SERVICE
        name = default_vest_name(address)
        if user_input is not None:
            action = user_input.get(CONF_SERVICE, "").strip()
            name = user_input.get(CONF_NAME, "").strip() or default_vest_name(address)
            if error := _action_error(action):
                errors[CONF_SERVICE] = error
            else:
                return self.async_create_entry(
                    title=name,
                    data={
                        CONF_ADDRESS: address,
                        CONF_SERVICE: action,
                    },
                )
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_NAME, default=name): str,
                    **_service_schema(action),
                }
            ),
            description_placeholders={"address": address},
            errors=errors,
        )

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        action = DEFAULT_SERVICE
        default = ""
        name = ""
        if user_input is not None:
            address = user_input[CONF_ADDRESS].strip().upper().replace("-", ":")
            action = user_input.get(CONF_SERVICE, "").strip()
            name = user_input.get(CONF_NAME, "").strip()
            default = address
            if not _MAC.match(address):
                errors[CONF_ADDRESS] = "invalid_address"
            elif error := _action_error(action):
                errors[CONF_SERVICE] = error
            else:
                await self.async_set_unique_id(address)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=name or default_vest_name(address),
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
                {
                    vol.Required(CONF_ADDRESS, default=default): str,
                    vol.Optional(CONF_NAME, default=name): str,
                    **_service_schema(action),
                }
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Remplacer le gilet ou modifier ses réglages sans perdre ses entités."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        old_address = entry.data[CONF_ADDRESS]
        address = old_address
        action = entry.options.get(CONF_SERVICE, entry.data.get(CONF_SERVICE, DEFAULT_SERVICE))
        name = entry.title
        if user_input is not None:
            address = user_input[CONF_ADDRESS].strip().upper().replace("-", ":")
            action = user_input.get(CONF_SERVICE, action).strip()
            submitted_name = user_input.get(CONF_NAME, name).strip()
            name = submitted_name
            if not _MAC.match(address):
                errors[CONF_ADDRESS] = "invalid_address"
            elif error := _action_error(action):
                errors[CONF_SERVICE] = error
            else:
                if address != old_address:
                    await self.async_set_unique_id(address)
                    self._abort_if_unique_id_configured()
                    _move_registry(self.hass, entry, old_address, address)
                    if not submitted_name or submitted_name == default_vest_name(old_address):
                        name = default_vest_name(address)
                elif not submitted_name:
                    name = default_vest_name(address)

                new_data = {**entry.data, CONF_ADDRESS: address, CONF_SERVICE: action}
                new_options = dict(entry.options)
                if CONF_SERVICE in new_options:
                    new_options[CONF_SERVICE] = action
                return self._async_save_and_abort(
                    entry,
                    unique_id=address,
                    title=name,
                    data=new_data,
                    options=new_options,
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ADDRESS, default=address): str,
                    vol.Optional(CONF_NAME, default=name): str,
                    **_service_schema(action),
                }
            ),
            errors=errors,
        )


class VestOptionsFlow(OptionsFlow):
    """Permet de changer l'action ESPHome et la capacité de la batterie."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        current_action = self.config_entry.options.get(
            CONF_SERVICE, self.config_entry.data.get(CONF_SERVICE, DEFAULT_SERVICE)
        )
        current_capacity = float(
            self.config_entry.options.get(CONF_BATTERY_CAPACITY, DEFAULT_BATTERY_CAPACITY_WH)
        )
        if user_input is not None:
            current_action = user_input.get(CONF_SERVICE, "").strip()
            raw_capacity = user_input.get(CONF_BATTERY_CAPACITY, current_capacity)
            try:
                capacity = float(raw_capacity)
            except (TypeError, ValueError):
                capacity = -1.0

            if error := _action_error(current_action):
                errors[CONF_SERVICE] = error
            if not (MIN_BATTERY_CAPACITY_WH <= capacity <= MAX_BATTERY_CAPACITY_WH):
                errors[CONF_BATTERY_CAPACITY] = "invalid_battery_capacity"

            if not errors:
                return self.async_create_entry(
                    data={
                        CONF_SERVICE: current_action,
                        CONF_BATTERY_CAPACITY: round(capacity, 1),
                    }
                )
            current_capacity = capacity if capacity > 0 else current_capacity

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    **_service_schema(current_action),
                    vol.Optional(CONF_BATTERY_CAPACITY, default=current_capacity): vol.Coerce(
                        float
                    ),
                }
            ),
            errors=errors,
        )
