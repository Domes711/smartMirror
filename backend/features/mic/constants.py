"""Fixed values of the `mic` feature. No logic. Topics are in shared/topics.py.

The assistant itself is not here. It is a Wyoming satellite, a separate
program that listens for the wake word and talks to Home Assistant. This
feature only sets it up, switches it, and borrows the microphone for a test.
"""

import os

SATELLITE_UNIT = "wyoming-satellite"
APPLY_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "apply-satellite-unit.sh")

# The usual name of the recording volume on USB microphones.
GAIN_CONTROL = "Mic"

# --------------------------------------------------------------------------- #
# recording
# --------------------------------------------------------------------------- #
MAX_RECORDING_S = 30
# The same quality the assistant hears. Half a minute has less than 1 MB.
SAMPLE_RATE = 16000
# The satellite needs a moment to let the microphone go.
RELEASE_WAIT_S = 1

# --------------------------------------------------------------------------- #
# settings until the first ones arrive, the same as in features/data/defaults.py
# --------------------------------------------------------------------------- #
DEFAULTS = {
    "device": "default",
    "satelliteName": "Smart Mirror",
    "wakeWord": "ok_nabu",
    "inputGain": 80,
}
