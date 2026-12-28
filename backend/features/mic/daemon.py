#!/usr/bin/env python3
"""Entrypoint of the `mic` feature: `python3 -m features.mic.daemon`.

Rules are in service.py, messages in mqtt.py, the device in driver.py. With
MIRROR_FAKE_HARDWARE=1 the device is only pretended.
"""

import logging
import signal
import threading

from features.mic import driver
from features.mic.fake_driver import FakeMic
from features.mic.mqtt import MicMqtt
from shared.bus import Bus
from shared.hardware import is_fake

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [mic] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)


def main() -> int:
    stop = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())

    bus = Bus("mic")
    MicMqtt(bus, FakeMic(use_mac=True) if is_fake() else driver).start()
    log.info("started%s", " with a pretend microphone" if is_fake() else "")
    stop.wait()
    bus.stop()
    log.info("stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
