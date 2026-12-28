"""Volume of sound cards through `amixer`, for the microphone and the speaker."""

import logging
import re
import subprocess

log = logging.getLogger(__name__)

_CARD = re.compile(r"CARD=([^,]+)")
_PERCENT = re.compile(r"\[(\d+)%\]")


def mixer_of(device: str) -> str:
    """The mixer of a sound device. `plughw:CARD=X,DEV=0` is right for playing
    and recording, but amixer knows it only as `hw:CARD=X`."""
    card = _CARD.search(device)
    return f"hw:CARD={card.group(1)}" if card else device


def controls(device: str) -> list[str]:
    """Names of the volumes the card has."""
    output = _amixer(device, "scontrols") or ""
    return re.findall(r"'([^']+)'", output)


def set_percent(device: str, control: str, percent: int) -> bool:
    return _amixer(device, "sset", control, f"{percent}%") is not None


def get_percent(device: str, control: str) -> int | None:
    found = _PERCENT.search(_amixer(device, "sget", control) or "")
    return int(found.group(1)) if found else None


def _amixer(device: str, *arguments: str) -> str | None:
    """None when it failed, the reason is in the log."""
    command = ["amixer", "-D", mixer_of(device), *arguments]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=10,
                                stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning("%s: %s", " ".join(command), type(e).__name__)
        return None
    if result.returncode != 0:
        log.warning("%s: %s", " ".join(command), result.stderr.strip())
        return None
    return result.stdout
