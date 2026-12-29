#!/usr/bin/env python3
"""Entrypoint of the `modules` feature: `python3 -m features.modules.daemon`.

Rules are in service.py, messages in mqtt.py, folders in disk.py.
"""

import logging
import signal
import threading

from features.modules.mqtt import ModulesMqtt
from shared.bus import Bus

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [modules] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)


def main() -> int:
    stop = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())

    bus = Bus("modules")
    ModulesMqtt(bus).start()
    log.info("started")
    stop.wait()
    bus.stop()
    log.info("stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
