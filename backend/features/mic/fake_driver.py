"""A pretend microphone for development and tests, used instead of driver.py
when MIRROR_FAKE_HARDWARE=1. The assistant is only pretended. A recording is
made by the microphone of the Mac, or it is a tone when that is not possible.
"""

import io
import json
import logging
import math
import os
import shutil
import struct
import subprocess
import tempfile
import time
import wave

from features.mic.constants import SAMPLE_RATE

log = logging.getLogger(__name__)

TONE_HZ = 440


class FakeMic:
    """The same functions as driver.py."""

    RELEASE_WAIT_S = 0

    def __init__(self, use_mac: bool = False):
        """use_mac: tests must never record anybody, so only the daemon asks
        for the real microphone."""
        self._mac_input = (
            mac_input() if use_mac and shutil.which("ffmpeg") else None)
        if self._mac_input:
            log.info("recording with %s", self._mac_input)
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
        if self._mac_input:
            return record_on_mac(self._mac_input, seconds)
        time.sleep(seconds)
        return tone(seconds)


def mac_input() -> str | None:
    """The microphone chosen in the system, unless it is a virtual one, such as
    BlackHole. Those only pass sound between programs and nobody speaks into
    them, so the built-in one is used instead."""
    try:
        result = subprocess.run(["system_profiler", "-json", "SPAudioDataType"],
                                capture_output=True, text=True, timeout=10)
        groups = json.loads(result.stdout)["SPAudioDataType"]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        return None
    inputs = [d for group in groups for d in group.get("_items", [])
              if d.get("coreaudio_device_input")]

    def rank(device: dict) -> tuple:
        transport = device.get("coreaudio_device_transport", "")
        return ("virtual" not in transport and "aggregate" not in transport,
                "coreaudio_default_audio_input_device" in device,
                transport.endswith("builtin"))
    best = max(inputs, key=rank, default=None)
    return best["_name"] if best else None


def record_on_mac(device: str, seconds: int) -> bytes:
    """The terminal needs a permission for the microphone, macOS asks the
    first time."""
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "recording.wav")
        result = subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error",
             "-f", "avfoundation", "-i", f":{device}", "-t", str(seconds),
             "-ac", "1", "-ar", str(SAMPLE_RATE), path],
            capture_output=True, text=True, timeout=seconds + 10,
            stdin=subprocess.DEVNULL)
        if result.returncode != 0:
            raise OSError(f"ffmpeg: {result.stderr.strip()[-300:]}")
        with open(path, "rb") as f:
            recording = f.read()
    if is_silent(recording):
        log.warning("the recording is silent, does the terminal have the "
                    "permission for the microphone?")
    return recording


def is_silent(recording: bytes) -> bool:
    with wave.open(io.BytesIO(recording)) as wav:
        return not any(wav.readframes(wav.getnframes()))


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
