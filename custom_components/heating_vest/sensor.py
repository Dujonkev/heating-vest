"""Capteurs : consigne, temps restant, batterie estimée et diagnostics Bluetooth."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from . import VestConfigEntry
from .const import COMMAND_STATUSES, LEVEL_POWER_WATTS
from .coordinator import VestCoordinator
from .entity import VestEntity
from .helpers import accumulate_daily_heating, autonomy_minutes

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: VestConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    c = entry.runtime_data
    async_add_entities(
        [
            VestTempSensor(c, "setpoint"),
            VestRemainingSensor(c, "remaining"),
            VestRssiSensor(c, "rssi"),
            VestLastSeenSensor(c, "last_seen"),
            VestHeatTimeSensor(c, "heat_today"),
            VestBatterySensor(c, "battery"),
            VestAutonomySensor(c, "autonomy"),
            VestLastCommandStatusSensor(c, "last_command_status"),
        ]
    )


class VestTempSensor(VestEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self) -> int | None:
        s = self.coordinator.state
        return s.temperature if s.power else None


class VestRemainingSensor(VestEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS
    _attr_suggested_unit_of_measurement = UnitOfTime.MINUTES

    @property
    def native_value(self) -> int:
        return self.coordinator.state.timer_remaining


class VestRssiSensor(VestEntity, SensorEntity):
    """Force du signal de la dernière annonce reçue."""

    _diagnostic_listener = True
    _attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
    _attr_native_unit_of_measurement = SIGNAL_STRENGTH_DECIBELS_MILLIWATT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self) -> int | None:
        return self.coordinator.rssi


class VestLastSeenSensor(VestEntity, RestoreSensor):
    """Heure de la dernière annonce reçue.

    Reste disponible hors de portée et se souvient de sa valeur après un
    redémarrage de Home Assistant.
    """

    _diagnostic_listener = True
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _restored: datetime | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_sensor_data()) is not None and isinstance(
            last.native_value, datetime
        ):
            self._restored = last.native_value

    @property
    def available(self) -> bool:
        return self.native_value is not None

    @property
    def native_value(self) -> datetime | None:
        return self.coordinator.last_seen_at or self._restored


class VestHeatTimeSensor(VestEntity, RestoreSensor):
    """Temps de chauffe cumulé aujourd'hui (remis à zéro à minuit).

    Compté tant que le gilet est à portée et chauffe. Les statistiques à long
    terme de Home Assistant donnent ensuite l'historique jour par jour.
    """

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator: VestCoordinator, key: str) -> None:
        super().__init__(coordinator, key)
        self._seconds = 0.0
        self._day = dt_util.now().date()
        self._last: datetime | None = None
        self._heating = False

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self) -> float:
        return round(self._seconds / 60, 1)

    @property
    def extra_state_attributes(self) -> dict[str, str]:
        return {"date": self._day.isoformat()}

    @callback
    def _handle_coordinator_update(self) -> None:
        """Remplace l'écriture directe pour éviter un double abonnement au coordinateur."""
        self._tick()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        last = await self.async_get_last_sensor_data()
        restored_day = (
            last_state.attributes.get("date") or last_state.attributes.get("jour")
            if last_state is not None
            else None
        )
        if (
            restored_day == self._day.isoformat()
            and last is not None
            and isinstance(last.native_value, (int, float))
        ):
            self._seconds = float(last.native_value) * 60
        self.async_on_remove(
            async_track_time_interval(self.hass, self._tick, timedelta(seconds=60))
        )
        self._tick()

    @callback
    def _tick(self, _now: datetime | None = None) -> None:
        now = dt_util.now()
        self._seconds, self._day = accumulate_daily_heating(
            self._seconds, self._day, self._last, now, self._heating
        )
        self._last = now
        self._heating = self.coordinator.available and self.coordinator.state.power
        self.async_write_ha_state()


class VestAutonomySensor(VestEntity, SensorEntity):
    """Temps de chauffe restant estimé, au niveau actuel ou au dernier utilisé."""

    _diagnostic_listener = True
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0

    @property
    def available(self) -> bool:
        return True

    def _minutes(self, level: int) -> int:
        c = self.coordinator
        return autonomy_minutes(c.battery_used_wh, c.battery_capacity_wh, level)

    @property
    def native_value(self) -> int:
        return self._minutes(self.coordinator.state.level)

    @property
    def extra_state_attributes(self) -> dict[str, int]:
        return {f"level_{level}_min": self._minutes(level) for level in LEVEL_POWER_WATTS}


class VestBatterySensor(VestEntity, RestoreSensor):
    """Pourcentage estimé de batterie restante sur la power bank."""

    _diagnostic_listener = True
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self) -> int:
        return self.coordinator.battery_percent

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "energy_used_wh": round(self.coordinator.battery_used_wh, 2),
            "capacity_wh": self.coordinator.battery_capacity_wh,
            "estimated_power_w": self.coordinator.estimated_power_watts,
        }

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None:
            raw_used = last_state.attributes.get("energy_used_wh")
            if isinstance(raw_used, (int, float)) and raw_used >= 0:
                self.coordinator.restore_battery_used_wh(float(raw_used))
                return
        last = await self.async_get_last_sensor_data()
        if last is not None and isinstance(last.native_value, (int, float)):
            pct = max(0.0, min(100.0, float(last.native_value)))
            restored_wh = (1.0 - pct / 100.0) * self.coordinator.battery_capacity_wh
            self.coordinator.restore_battery_used_wh(restored_wh)


class VestLastCommandStatusSensor(VestEntity, SensorEntity):
    """Statut de la dernière commande envoyée au gilet."""

    _diagnostic_listener = True
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = COMMAND_STATUSES
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self) -> str | None:
        return self.coordinator.last_command_status
