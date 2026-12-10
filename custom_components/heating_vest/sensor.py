"""Capteurs : consigne, temps restant et diagnostics Bluetooth."""
from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import (
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfTemperature,
    UnitOfTime,
)

from homeassistant.core import callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .entity import VestEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    c = entry.runtime_data
    async_add_entities(
        [
            VestTempSensor(c, "setpoint"),
            VestRemainingSensor(c, "remaining"),
            VestRssiSensor(c, "rssi"),
            VestLastSeenSensor(c, "last_seen"),
            VestHeatTimeSensor(c, "heat_today"),
        ]
    )


class VestTempSensor(VestEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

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

    def __init__(self, coordinator, key: str) -> None:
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
        return {"jour": self._day.isoformat()}

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        last = await self.async_get_last_sensor_data()
        if (
            last_state is not None
            and last is not None
            and last_state.attributes.get("jour") == self._day.isoformat()
            and isinstance(last.native_value, (int, float))
        ):
            self._seconds = float(last.native_value) * 60
        self.async_on_remove(
            self.coordinator.async_add_listener(self._tick, diagnostic=False)
        )
        self.async_on_remove(
            async_track_time_interval(self.hass, self._tick, timedelta(seconds=60))
        )
        self._tick()

    @callback
    def _tick(self, _now=None) -> None:
        now = dt_util.now()
        if self._last is not None and self._heating:
            self._seconds += max(0.0, (now - self._last).total_seconds())
        if now.date() != self._day:
            self._day = now.date()
            self._seconds = 0.0
        self._last = now
        self._heating = self.coordinator.available and self.coordinator.state.power
        self.async_write_ha_state()
