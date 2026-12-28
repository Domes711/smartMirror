"""A pretend radar for development and tests, used instead of driver.py when
MIRROR_FAKE_HARDWARE=1. It sees what it is told to.
"""

import time

FRAME_INTERVAL_S = 0.1


class FakeRadar:
    def __init__(self):
        self.targets = []       # [(x, y, speed)] as the sensor would measure them

    def read_targets(self) -> list:
        time.sleep(FRAME_INTERVAL_S)
        return list(self.targets)
