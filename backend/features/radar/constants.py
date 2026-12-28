"""Fixed values of the `radar` feature. No logic. Topics are in
shared/topics.py."""

# --------------------------------------------------------------------------- #
# LD2450 on the serial port, engineering mode
# --------------------------------------------------------------------------- #
SERIAL_DEVICE = "/dev/ttyAMA0"
SERIAL_BAUD = 256000
SERIAL_TIMEOUT_S = 1

FRAME_HEADER = bytes([0xAA, 0xFF, 0x03, 0x00])
FRAME_FOOTER = bytes([0x55, 0xCC])
FRAME_LEN = 30      # header 4, three targets of 8, footer 2

# --------------------------------------------------------------------------- #
# settings until the first ones arrive, the same as in features/data/defaults.py
# --------------------------------------------------------------------------- #
DEFAULTS = {
    "zone": {"x": 400, "y": 1500},   # half of the width and the depth
    "xOffset": 0,
    "invertX": False,
    "enterFrames": 3,
    "maxRangeMm": 6000,
    "minSpeed": 0,
    "alpha": 0.3,
    "deadbandMm": 60,
    "exclusions": [],
}

# --------------------------------------------------------------------------- #
# tracking
# --------------------------------------------------------------------------- #
# The radar loses people who stand still, so it waits before saying that
# somebody left. The distance sensor notices it sooner.
ABSENCE_TIMEOUT_S = 60
SMOOTH_GATE_MM = 600        # how far a target can move and still be the same
SMOOTH_MAX_MISSES = 5       # frames without a target before it is forgotten
EXCLUSION_RADIUS_MM = 250   # around a learned ghost
EXCLUSION_GRID_MM = 150     # ghosts are rounded to this

# --------------------------------------------------------------------------- #
# live data and calibration
# --------------------------------------------------------------------------- #
STREAM_TIMEOUT_S = 6        # without a renewal
STREAM_INTERVAL_S = 0.1
CALIBRATION_FRAMES = 10     # the last ones, their average is used
BACKGROUND_TIME_S = 10      # how long an empty room is watched
