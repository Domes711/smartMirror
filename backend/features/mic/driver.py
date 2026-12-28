"""The microphone and the satellite on the mirror: systemd, amixer, arecord."""

import os
import subprocess
import tempfile

from features.mic.constants import (
    APPLY_SCRIPT, GAIN_CONTROL, RELEASE_WAIT_S, SAMPLE_RATE, SATELLITE_UNIT,
)
from shared import systemctl, volume

__all__ = ["RELEASE_WAIT_S", "apply_satellite", "is_listening", "record",
           "set_gain", "set_listening"]


def is_listening() -> bool:
    return systemctl.is_active(SATELLITE_UNIT)


def set_listening(active: bool) -> None:
    systemctl.run("start" if active else "stop", SATELLITE_UNIT)


def apply_satellite(device: str, name: str, wake_word: str) -> None:
    """Write the unit of the satellite and restart it if it runs. The script
    does nothing when the unit already is as it should be."""
    systemctl.run_privileged_script(APPLY_SCRIPT, device, name, wake_word)


def set_gain(device: str, percent: int) -> None:
    volume.set_percent(device, GAIN_CONTROL, percent)


def record(device: str, seconds: int) -> bytes:
    """A WAV file. The microphone must be free."""
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "recording.wav")
        result = subprocess.run(
            ["arecord", "-D", device, "-d", str(seconds), "-f", "S16_LE",
             "-r", str(SAMPLE_RATE), "-c", "1", "-t", "wav", path],
            capture_output=True, text=True, timeout=seconds + 5,
            stdin=subprocess.DEVNULL)
        if result.returncode != 0:
            raise OSError(f"arecord: {result.stderr.strip()[-300:]}")
        with open(path, "rb") as f:
            return f.read()
