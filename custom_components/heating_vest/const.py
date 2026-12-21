"""Constantes du gilet chauffant."""

from __future__ import annotations

DOMAIN = "heating_vest"
CONF_ADDRESS = "address"
CONF_NAME = "name"

# Niveau -> température de consigne envoyée (relevée dans l'appli officielle)
LEVEL_TEMPS: dict[str, int] = {"1": 40, "2": 50, "3": 60}

# Modes préréglés pour l'entité Climate
PRESET_LOW = "low"
PRESET_MEDIUM = "medium"
PRESET_HIGH = "high"
LEVEL_TO_PRESET: dict[str, str] = {
    "1": PRESET_LOW,
    "2": PRESET_MEDIUM,
    "3": PRESET_HIGH,
}
PRESET_TO_LEVEL: dict[str, str] = {
    PRESET_LOW: "1",
    PRESET_MEDIUM: "2",
    PRESET_HIGH: "3",
}

# Mode Boost : 60 °C pendant 15 min
BOOST_LEVEL = "3"
BOOST_MINUTES = 15

# Estimation de batterie (power bank)
CONF_BATTERY_CAPACITY = "battery_capacity_wh"
DEFAULT_BATTERY_CAPACITY_WH = 37.0  # 10 000 mAh @ 3,7 V
MIN_BATTERY_CAPACITY_WH = 5.0
MAX_BATTERY_CAPACITY_WH = 200.0
LEVEL_POWER_WATTS: dict[int, float] = {1: 5.0, 2: 7.5, 3: 10.0}
DEFAULT_HEATING_WATTS = 7.5

CMD_TEMP = 0x01
CMD_TIMER = 0x02
CMD_POWER = 0x03
POWER_ON = 0x97
POWER_OFF = 0x99

STATUS_PREFIX = bytes.fromhex("eebc35000a")
UNAVAILABLE_AFTER = 90  # secondes sans annonce
# Vérification de la disponibilité et rafraîchissement des capteurs de diagnostic
DIAGNOSTIC_INTERVAL = 30  # secondes

# Envoi d'une commande : nombre d'émissions, puis attente de la confirmation
COMMAND_ATTEMPTS = 3
CONFIRM_CHECKS = 6
CONFIRM_INTERVAL = 0.5  # secondes
TIMER_CONFIRM_TOLERANCE_MIN = 2

# Statuts de la dernière commande (capteur de diagnostic)
CMD_STATUS_OK = "ok"
CMD_STATUS_OUT_OF_RANGE = "out_of_range"
CMD_STATUS_TIMEOUT = "timeout"
CMD_STATUS_ERROR = "error"
COMMAND_STATUSES: list[str] = [
    CMD_STATUS_OK,
    CMD_STATUS_OUT_OF_RANGE,
    CMD_STATUS_TIMEOUT,
    CMD_STATUS_ERROR,
]

# Émission des commandes : action ESPHome (recommandé) ou BlueZ local si vide
CONF_SERVICE = "esphome_action"
DEFAULT_SERVICE = "esphome.gilet_chauffant_ble_send_adv"
ADV_DURATION_MS = 1500
