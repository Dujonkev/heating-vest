"""Gestion des problèmes (Repairs) pour l'intégration Gilet chauffant."""

from __future__ import annotations

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN

ISSUE_ESPHOME_ACTION_MISSING = "esphome_action_missing"


def esphome_action_issue_id(entry_id: str) -> str:
    """Identifiant unique du problème d'action ESPHome manquante pour une entrée."""
    return f"{ISSUE_ESPHOME_ACTION_MISSING}_{entry_id}"


@callback
def async_check_esphome_action_issue(
    hass: HomeAssistant, entry_id: str, action: str | None
) -> None:
    """Crée ou supprime l'alerte Repair selon la disponibilité de l'action ESPHome."""
    issue_id = esphome_action_issue_id(entry_id)
    if not action:
        ir.async_delete_issue(hass, DOMAIN, issue_id)
        return

    domain, _, service = action.partition(".")
    if domain and service and hass.services.has_service(domain, service):
        ir.async_delete_issue(hass, DOMAIN, issue_id)
        return

    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id,
        is_fixable=False,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=ISSUE_ESPHOME_ACTION_MISSING,
        translation_placeholders={"action": action},
    )


@callback
def async_delete_esphome_action_issue(hass: HomeAssistant, entry_id: str) -> None:
    """Supprime l'alerte Repair liée à l'entrée."""
    ir.async_delete_issue(hass, DOMAIN, esphome_action_issue_id(entry_id))
