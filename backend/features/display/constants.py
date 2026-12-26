"""Fixed values of the `display` feature: DDC/CI codes of the Dell U2515H and
how settings map to them. No logic. Topics are in shared/topics.py.
"""

# --------------------------------------------------------------------------- #
# DDC/CI, VESA VCP feature codes
# --------------------------------------------------------------------------- #
VCP_BRIGHTNESS = "10"
VCP_CONTRAST = "12"
VCP_COLOR_PRESET = "14"
VCP_RED_GAIN = "16"
VCP_GREEN_GAIN = "18"
VCP_BLUE_GAIN = "1A"
VCP_POWER = "D6"
VCP_DISPLAY_MODE = "DC"

POWER_ON = "0x01"
POWER_STANDBY = "0x04"

COLOR_PRESETS = {
    "5000k": "0x04",
    "6500k": "0x05",
    "7500k": "0x06",
    "9300k": "0x08",
    "10000k": "0x09",
    "user1": "0x0B",
    "user2": "0x0C",
}

DISPLAY_MODES = {
    "standard": "0x00",
    "movie": "0x03",
    "games": "0x05",
}

# --------------------------------------------------------------------------- #
# settings and state
# --------------------------------------------------------------------------- #
# Setting -> (code, names of its values or None for a number). In this order:
# a mode and a preset change the values that come after them.
SETTINGS = {
    "mode": (VCP_DISPLAY_MODE, DISPLAY_MODES),
    "preset": (VCP_COLOR_PRESET, COLOR_PRESETS),
    "red": (VCP_RED_GAIN, None),
    "green": (VCP_GREEN_GAIN, None),
    "blue": (VCP_BLUE_GAIN, None),
    "contrast": (VCP_CONTRAST, None),
    "brightnessDay": (VCP_BRIGHTNESS, None),
}

# What is read from the monitor and reported in display/state.
STATE = {
    "brightness": VCP_BRIGHTNESS,
    "contrast": VCP_CONTRAST,
    "red": VCP_RED_GAIN,
    "green": VCP_GREEN_GAIN,
    "blue": VCP_BLUE_GAIN,
}

# Until the first settings arrive.
DEFAULT_OFF_DELAY_S = 30
