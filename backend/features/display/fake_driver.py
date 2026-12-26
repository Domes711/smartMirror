"""A pretend monitor for development and tests, used instead of driver.py when
MIRROR_FAKE_HARDWARE=1. It remembers the values and writes them to the log.
"""

import logging

from features.display.constants import (
    DISPLAY_MODES, POWER_STANDBY, VCP_BLUE_GAIN, VCP_BRIGHTNESS, VCP_CONTRAST,
    VCP_DISPLAY_MODE, VCP_GREEN_GAIN, VCP_POWER, VCP_RED_GAIN,
)

log = logging.getLogger(__name__)


class FakeDriver:
    """The same functions as driver.py."""

    POWER_ON_WAIT_S = 0

    def __init__(self):
        self.values = {
            VCP_POWER: int(POWER_STANDBY, 16), VCP_BRIGHTNESS: 75, VCP_CONTRAST: 70,
            VCP_RED_GAIN: 100, VCP_GREEN_GAIN: 100, VCP_BLUE_GAIN: 100}

    def init_monitor(self) -> None:
        self.ddcutil_setvcp(VCP_DISPLAY_MODE, DISPLAY_MODES["standard"])

    def ddcutil_setvcp(self, feature: str, value: str) -> bool:
        log.info("pretend monitor: VCP %s = %s", feature, value)
        self.values[feature] = int(value, 0)
        return True

    def ddcutil_getvcp(self, feature: str) -> int | None:
        return self.values.get(feature)
