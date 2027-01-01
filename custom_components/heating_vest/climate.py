"""Entité Climate (thermostat) pour le gilet chauffant."""

from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import VestConfigEntry
from .const import (
    DOMAIN,
    LEVEL_TEMPS,
    LEVEL_TO_PRESET,
    PRESET_HIGH,
    PRESET_LOW,
    PRESET_MEDIUM,
    PRESET_TO_LEVEL,
)
from .entity import VestEntity
from .helpers import temperature_to_level

PARALLEL_UPDATES = 1

# Clés des paramètres de climate.set_temperature. Écrites en toutes lettres : les
# constantes ATTR_* sont dépréciées depuis HA 2027.1 (retrait prévu en 2028.2).
ATTR_HVAC_MODE = "hvac_mode"
ATTR_TEMPERATURE = "temperature"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: VestConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([VestClimate(entry.runtime_data, "climate")])


if hasattr(ClimateEntity, "native_target_temperature"):
    _VestClimateBase = ClimateEntity
else:

    class _VestClimateBase(ClimateEntity):
        """Anciens noms des températures, pour les versions de HA sans les « native_* »."""

        @property
        def temperature_unit(self) -> str:
            return self._attr_native_temperature_unit

        @property
        def target_temperature(self) -> float | None:
            return self.native_target_temperature


class VestClimate(VestEntity, _VestClimateBase):
    """Thermostat natif permettant l'usage avec la carte Thermostat, Assist et HomeKit."""

    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.HEAT]
    _attr_preset_modes = [PRESET_LOW, PRESET_MEDIUM, PRESET_HIGH]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.PRESET_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    _attr_min_temp = 40.0
    _attr_max_temp = 60.0
    _attr_target_temperature_step = 10.0

    @property
    def hvac_mode(self) -> HVACMode:
        return HVACMode.HEAT if self.coordinator.state.power else HVACMode.OFF

    @property
    def hvac_action(self) -> HVACAction:
        return HVACAction.HEATING if self.coordinator.state.power else HVACAction.OFF

    @property
    def native_target_temperature(self) -> float | None:
        state = self.coordinator.state
        if state.temperature > 0:
            return float(state.temperature)
        level = str(state.level)
        if level in LEVEL_TEMPS:
            return float(LEVEL_TEMPS[level])
        return None

    @property
    def preset_mode(self) -> str | None:
        return LEVEL_TO_PRESET.get(str(self.coordinator.state.level))

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode == HVACMode.HEAT:
            await self.coordinator.async_turn_on()
        elif hvac_mode == HVACMode.OFF:
            await self.coordinator.async_turn_off()

    async def async_turn_on(self) -> None:
        await self.coordinator.async_turn_on()

    async def async_turn_off(self) -> None:
        await self.coordinator.async_turn_off()

    async def async_set_temperature(self, **kwargs: Any) -> None:
        if kwargs.get(ATTR_HVAC_MODE) == HVACMode.OFF:
            await self.coordinator.async_turn_off()
            return
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return
        level = temperature_to_level(float(temperature))
        if not self.coordinator.state.power:
            await self.coordinator.async_turn_on()
        await self.coordinator.async_set_level(level)

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        level = PRESET_TO_LEVEL.get(preset_mode)
        if level is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_preset",
                translation_placeholders={"preset": preset_mode},
            )
        if not self.coordinator.state.power:
            await self.coordinator.async_turn_on()
        await self.coordinator.async_set_level(level)
