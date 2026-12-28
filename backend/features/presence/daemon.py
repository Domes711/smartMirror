#!/usr/bin/env python3
"""Entrypoint of the `presence` feature: `python3 -m features.presence.daemon`.

The decision is in combiner.py, messages in mqtt.py. It has no device.
"""

import logging
import signal
import threading

from features.presence.mqtt import PresenceMqtt
from shared.bus import Bus

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [presence] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)


def main() -> int:
    stop = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())

    bus = Bus("presence")
    PresenceMqtt(bus).start()
    log.info("started")
    stop.wait()
    bus.stop()
    log.info("stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
