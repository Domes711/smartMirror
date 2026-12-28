"""A pretend speaker for development and tests, used instead of driver.py when
MIRROR_FAKE_HARDWARE=1. It remembers the volume.
"""

import logging

log = logging.getLogger(__name__)


class FakeSpeaker:
    """The same functions as driver.py."""

    def __init__(self):
        self.volume = 50

    def set_volume(self, device: str, percent: int) -> None:
        log.info("pretend speaker: %s, volume %d %%", device, percent)
        self.volume = percent

    def get_volume(self, device: str) -> int | None:
        return self.volume
