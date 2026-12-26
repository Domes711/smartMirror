#!/usr/bin/env python3
"""Entrypoint of the `display` feature: `python3 -m features.display.daemon`.

Rules are in service.py, messages in mqtt.py, the monitor in driver.py. With
MIRROR_FAKE_HARDWARE=1 the monitor is only pretended.
"""

import logging
import os
import signal
import threading

from features.display import driver
from features.display.fake_driver import FakeDriver
from features.display.mqtt import DisplayMqtt
from shared.bus import Bus

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [display] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)


def main() -> int:
    stop = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())

    is_fake = os.environ.get("MIRROR_FAKE_HARDWARE") == "1"
    bus = Bus("display")
    DisplayMqtt(bus, FakeDriver() if is_fake else driver).start()
    log.info("started%s", " with a pretend monitor" if is_fake else "")
    stop.wait()
    bus.stop()
    log.info("stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
