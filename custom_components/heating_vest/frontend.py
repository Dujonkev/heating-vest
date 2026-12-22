"""Carte Lovelace embarquée : servie par l'intégration et chargée automatiquement."""

from __future__ import annotations

from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import DOMAIN

CARD_FILENAME = "heating-vest-card.js"
CARD_URL = f"/{DOMAIN}_static/{CARD_FILENAME}"


async def async_register_card(hass: HomeAssistant) -> None:
    """Déclare la carte une fois au démarrage de l'intégration."""
    # Sans l'interface web (tests, installations minimales), la carte n'a rien à charger.
    if "frontend" not in hass.config.components:
        return
    from homeassistant.components.frontend import add_extra_js_url
    from homeassistant.components.http import StaticPathConfig

    path = Path(__file__).parent / "www" / CARD_FILENAME
    await hass.http.async_register_static_paths([StaticPathConfig(CARD_URL, str(path), True)])
    # Le numéro de version force le rechargement de la carte après une mise à jour.
    integration = await async_get_integration(hass, DOMAIN)
    add_extra_js_url(hass, f"{CARD_URL}?v={integration.version}")
