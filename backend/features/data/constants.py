"""Fixed values of the `data` feature: allowed values, limits and formats.

No logic. Settings of devices are in defaults.py, MQTT topics in
shared/topics.py.
"""

import re

TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
MAX_INT = 2 ** 63 - 1   # the largest number SQLite can store

# How long to wait after the start for core/state and modules/state from the
# broker. Without them everything is sent as it is and corrected later.
START_WAIT_S = 1

# --------------------------------------------------------------------------- #
# scenes and modules
# --------------------------------------------------------------------------- #
PLACEMENTS = ("region", "overlay")
POSITIONS = (
    "top_bar", "top_left", "top_center", "top_right",
    "upper_third", "middle_center", "lower_third",
    "bottom_left", "bottom_center", "bottom_right", "bottom_bar",
)

# Lowest and highest value of the five cron fields: minute, hour, day of the
# month, month, day of the week (0 and 7 are Sunday).
CRON_LIMITS = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))
CRON_ITEM = re.compile(r"(?:\*|(\d{1,2})(?:-(\d{1,2}))?)(?:/(\d{1,2}))?")

# --------------------------------------------------------------------------- #
# AI workshop
# --------------------------------------------------------------------------- #
AI_STATUSES = ("draft", "installed")
AI_ROLES = ("user", "assistant", "sys")
