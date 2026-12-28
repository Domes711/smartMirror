"""Allowed settings of every device, their default values and types.

The database holds only what somebody changed, everything else comes from
here. No SQL and no MQTT. A new setting is added here, without a migration.
"""

import copy
import math
from typing import Any, Callable, NamedTuple

# Devices whose settings each person can have different.
PER_PROFILE = ("display", "core")


# --------------------------------------------------------------------------- #
# types of values
# --------------------------------------------------------------------------- #
def _bool(value) -> bool:
    return isinstance(value, bool)


def _int(value) -> bool:
    # bool is a subclass of int in Python, but true is not a number here.
    return isinstance(value, int) and not isinstance(value, bool)


def _number(value) -> bool:
    return _int(value) or (isinstance(value, float) and math.isfinite(value))


def _text(value) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _plain_text(value) -> bool:
    """For the unit file of the assistant, where quotes and other special
    characters would mean something else. Letters of any language are fine."""
    return _text(value) and all(c.isalnum() or c in " ._:=,-" for c in value)


def _percent(value) -> bool:
    return _int(value) and 0 <= value <= 100


def _off_delay(value) -> bool:
    return _int(value) and 30 <= value <= 300


def _zone(value) -> bool:
    return (isinstance(value, dict) and set(value) == {"x", "y"}
            and all(_number(v) for v in value.values()))


def _points(value) -> bool:
    """[[x, y], ...]"""
    return isinstance(value, list) and all(
        isinstance(p, list) and len(p) == 2 and all(_number(v) for v in p)
        for p in value)


def _or_null(check: Callable[[Any], bool]) -> Callable[[Any], bool]:
    return lambda value: value is None or check(value)


# --------------------------------------------------------------------------- #
# settings
# --------------------------------------------------------------------------- #
# No default: left out of the result until somebody sets it, so the monitor
# keeps its own value. None cannot say this, it is a real value of some keys.
UNSET = object()


class Setting(NamedTuple):
    check: Callable[[Any], bool]
    default: Any = UNSET


SETTINGS = {
    "camera": {
        "rotation": Setting(_int, 180),
        "resolutionWidth": Setting(_int, 640),
        "resolutionHeight": Setting(_int, 480),
        "framerate": Setting(_int, 15),
        "recognitionTolerance": Setting(_number, 0.5),
        "brightness": Setting(_number, 0.0),
        "contrast": Setting(_number, 1.0),
        "saturation": Setting(_number, 1.0),
        "sharpness": Setting(_number, 1.0),
        "autoExposure": Setting(_bool, True),
        "exposureTimeUs": Setting(_or_null(_int), None),
        "exposureValue": Setting(_number, 0.0),
        "autoWhiteBalance": Setting(_bool, True),
        "awbMode": Setting(_text, "Auto"),
        "analogueGain": Setting(_or_null(_number), None),
        "noiseReduction": Setting(_text, "Fast"),
    },
    "radar": {
        "zone": Setting(_zone, {"x": 400, "y": 1500}),
        "xOffset": Setting(_number, 0),
        "invertX": Setting(_bool, False),
        "enterFrames": Setting(_int, 3),
        "maxRangeMm": Setting(_number, 6000),
        "minSpeed": Setting(_number, 0),
        "alpha": Setting(_number, 0.3),
        "deadbandMm": Setting(_number, 60),
        "exclusions": Setting(_points, []),
    },
    "distance": {
        "warnCm": Setting(_number, 30),
        "maxRangeCm": Setting(_number, 400),
        "avgWindowMs": Setting(_int, 1000),
        "absentAfterN": Setting(_int, 3),
    },
    "mic": {
        "device": Setting(_plain_text, "default"),
        "satelliteName": Setting(_plain_text, "Smart Mirror"),
        "wakeWord": Setting(_plain_text, "ok_nabu"),
        "inputGain": Setting(_percent, 80),
    },
    "speaker": {
        "device": Setting(_text, "default"),
        "volume": Setting(_percent, 60),
    },
    "display": {
        "brightnessDay": Setting(_percent, 80),
        "contrast": Setting(_percent),
        "red": Setting(_percent),
        "green": Setting(_percent),
        "blue": Setting(_percent),
        "preset": Setting(_text),
        "mode": Setting(_text),
        "offDelayS": Setting(_off_delay, 30),
    },
    "core": {
        "dimTimeoutS": Setting(_int, 30),
    },
}


def values(device: str) -> dict:
    """The defaults of a device, a new copy every time."""
    return {key: copy.deepcopy(setting.default)
            for key, setting in SETTINGS[device].items()
            if setting.default is not UNSET}


def is_valid(device: str, key: str, value) -> bool:
    setting = SETTINGS[device].get(key)
    return setting is not None and setting.check(value)
