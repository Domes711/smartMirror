"""The volume of the speaker on the mirror."""

import logging

from features.speaker.constants import VOLUME_CONTROLS
from shared import volume

log = logging.getLogger(__name__)


def _control(device: str) -> str | None:
    available = volume.controls(device)
    for name in VOLUME_CONTROLS:
        if name in available:
            return name
    log.warning("%s has no known volume, only %s", device, available)
    return None


def set_volume(device: str, percent: int) -> None:
    control = _control(device)
    if control:
        volume.set_percent(device, control, percent)


def get_volume(device: str) -> int | None:
    """What the card really has, None when it cannot be read."""
    control = _control(device)
    return volume.get_percent(device, control) if control else None
