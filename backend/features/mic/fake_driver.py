"""A pretend microphone for development and tests, used instead of driver.py
when MIRROR_FAKE_HARDWARE=1. It always hears the same tone.
"""

import io
import logging
import math
import struct
import time
import wave

from features.mic.constants import SAMPLE_RATE

log = logging.getLogger(__name__)

TONE_HZ = 440


class FakeMic:
    """The same functions as driver.py."""

    RELEASE_WAIT_S = 0

    def __init__(self):
        self.listening = False

    def is_listening(self) -> bool:
        return self.listening

    def set_listening(self, active: bool) -> None:
        log.info("pretend assistant: %s", "on" if active else "off")
        self.listening = active

    def apply_satellite(self, device: str, name: str, wake_word: str) -> None:
        log.info("pretend assistant: %s, %s, %s", device, name, wake_word)

    def set_gain(self, device: str, percent: int) -> None:
        log.info("pretend microphone: gain %d %%", percent)

    def record(self, device: str, seconds: int) -> bytes:
        time.sleep(seconds)
        return tone(seconds)


def tone(seconds: float) -> bytes:
    file = io.BytesIO()
    with wave.open(file, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(b"".join(
            struct.pack("<h", int(8000 * math.sin(2 * math.pi * TONE_HZ * n / SAMPLE_RATE)))
            for n in range(int(seconds * SAMPLE_RATE))))
    return file.getvalue()
