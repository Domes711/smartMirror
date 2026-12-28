"""A pretend distance sensor for development and tests, used instead of
driver.py when MIRROR_FAKE_HARDWARE=1. It measures what it is told to.
"""

import time

from features.distance.constants import SAMPLE_INTERVAL_S


class FakeSonar:
    def __init__(self):
        self.cm = None      # None is an empty room

    def read_cm(self) -> float | None:
        time.sleep(SAMPLE_INTERVAL_S)
        return self.cm
