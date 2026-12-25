#!/usr/bin/env python3
"""Entrypoint of the `data` feature: `python3 -m features.data.daemon`.

Prepares the database and starts the messages. The only process that opens the
database. Rules are in service.py, messages in mqtt.py.
"""

import logging
import signal
import threading

from features.data import db, seed
from features.data.mqtt import DataMqtt
from shared.bus import Bus

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [data] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)


def main() -> int:
    stop = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())

    # When this fails, the process ends without saying it is online.
    db.init()
    seed.run()

    bus = Bus("data")
    DataMqtt(bus).start()
    log.info("started")
    stop.wait()
    bus.stop()
    log.info("stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
