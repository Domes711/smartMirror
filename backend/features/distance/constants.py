"""Fixed values of the `distance` feature, an HC-SR04 ultrasonic sensor. No
logic. Topics are in shared/topics.py."""

# --------------------------------------------------------------------------- #
# HC-SR04. A pulse on TRIG sends a ping, ECHO stays high until it returns.
# --------------------------------------------------------------------------- #
GPIO_TRIG = 23      # BCM numbers, pins 16 and 18 on the board
GPIO_ECHO = 24
TRIGGER_PULSE_S = 0.00001
SPEED_OF_SOUND_CM_PER_S = 34300     # at 20 °C
ECHO_TIMEOUT_S = 0.03               # about 515 cm, more than the sensor can do
SAMPLE_INTERVAL_S = 0.2             # it needs at least 60 ms between pings

# --------------------------------------------------------------------------- #
# settings until the first ones arrive, the same as in features/data/defaults.py
# --------------------------------------------------------------------------- #
DEFAULTS = {
    "warnCm": 30,
    "maxRangeCm": 400,
    "avgWindowMs": 1000,
    "absentAfterN": 3,
}

STREAM_TIMEOUT_S = 6        # live data without a renewal
