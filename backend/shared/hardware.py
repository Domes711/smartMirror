"""Whether the devices are only pretended, for development on a Mac."""

import os


def is_fake() -> bool:
    return os.environ.get("MIRROR_FAKE_HARDWARE") == "1"
