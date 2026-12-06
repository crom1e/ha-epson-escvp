"""Constants for the Epson ESC/VP.net integration."""

from __future__ import annotations

DOMAIN = "epson_escvp"
DEFAULT_PORT = 3629
MANUFACTURER = "Epson"

CONF_PASSWORD = "password"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_TOLERANCE = "tolerance"
CONF_SLOT_PREFIX = "slot_"
CONF_PROBE = "probe_slots"

DEFAULT_SCAN_INTERVAL = 20
MIN_SCAN_INTERVAL = 10
MAX_SCAN_INTERVAL = 120
DEFAULT_TOLERANCE = 5

SLOT_COUNT = 10
RECALL_TIMEOUT = 90
POWER_TIMEOUT = 90
COMMAND_TIMEOUT = 10

# Power state codes returned by PWR?
PWR_STANDBY = "00"
PWR_ON = "01"
PWR_WARMUP = "02"
PWR_COOLDOWN = "03"
PWR_STANDBY_NET_OFF = "04"
PWR_ABNORMAL = "05"
PWR_STANDBY_09 = "09"

POWER_STATES: dict[str, str] = {
    PWR_STANDBY: "standby",
    PWR_ON: "on",
    PWR_WARMUP: "warming_up",
    PWR_COOLDOWN: "cooling_down",
    PWR_STANDBY_NET_OFF: "standby_network_off",
    PWR_ABNORMAL: "abnormal_standby",
    PWR_STANDBY_09: "standby",
}
POWER_STATE_OPTIONS = sorted(set(POWER_STATES.values()))

# Value tables (EH-TW9400 family). Unknown codes are shown as "Code XX".
ASPECT_VALUES: dict[str, str] = {
    "00": "Normal",
    "30": "Auto",
    "40": "Full",
    "50": "Zoom",
    "80": "Anamorphic Wide",
    "90": "Horizontal Squeeze",
}
CMODE_VALUES: dict[str, str] = {
    "06": "Dynamic",
    "0C": "Bright Cinema",
    "07": "Natural",
    "15": "Cinema",
    "22": "Digital Cinema",
}
# Model-specific tables: kept generic, unknown codes fall back to "Code XX".
GAMMA_VALUES: dict[str, str] = {"20": "2.0", "21": "2.1", "22": "2.2", "23": "2.3", "24": "2.4"}
FI_VALUES: dict[str, str] = {}
IMGPRESET_VALUES: dict[str, str] = {"00": "Off", **{f"0{i}": f"Preset {i}" for i in range(1, 6)}}
DYNRANGE_VALUES: dict[str, str] = {"00": "Mode 0", "01": "Mode 1"}
OVSCAN_VALUES: dict[str, str] = {"00": "Off", "04": "4%", "08": "8%"}
LUMINANCE_VALUES: dict[str, str] = {"00": "High", "01": "Eco", "02": "Medium"}
IRIS_VALUES: dict[str, str] = {"00": "Off", "01": "Normal", "02": "High speed"}

ERROR_CODES: dict[str, str] = {
    "00": "No error",
    "01": "Fan error",
    "03": "Lamp failure at power on",
    "04": "High internal temperature",
    "06": "Lamp error",
    "07": "Open lamp cover door error",
    "08": "Cinema filter error",
    "09": "Electric dual-layered capacitor is disconnected",
    "0A": "Auto iris error",
    "0B": "Subsystem error",
    "0C": "Low air flow error",
    "0D": "Air filter air flow sensor error",
    "0E": "Power supply unit error",
    "0F": "Shutter error",
    "10": "Cooling system error",
}

# Queries probed during capability discovery (key -> used by entity).
DISCOVERY_KEYS: tuple[str, ...] = (
    "MUTE",
    "FREEZE",
    "BRIGHT",
    "CONTRAST",
    "SHARP",
    "DENSITY",
    "TINT",
    "CTEMP",
    "GAMMA",
    "FI",
    "IMGPRESET",
    "DYNRANGE",
    "HDRMODE",
    "OVSCAN",
    "4KENHANCE",
    "LUMINANCE",
    "SIGNAL",
    "RESOL",
    "IRIS",
    "ERR",
)

# Always polled while the projector is on.
CORE_KEYS: tuple[str, ...] = ("SOURCE", "ASPECT", "CMODE")
LENS_KEYS: tuple[str, ...] = ("ZOOM", "FOCUS", "LENS", "HLENS")

# Remote KEY codes (ESC/VP21 "KEY xx").
REMOTE_KEYS: dict[str, str] = {
    "menu": "03",
    "up": "35",
    "down": "36",
    "left": "37",
    "right": "38",
    "enter": "16",
    "back": "05",
    "home": "3C",
}
