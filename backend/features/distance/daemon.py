#!/usr/bin/env python3
"""Entrypoint of the `distance` feature: `python3 -m features.distance.daemon`.

Reads the sensor on its own thread and passes everything to the thread of the
bus. Rules are in service.py, messages in mqtt.py, the sensor in driver.py.
With MIRROR_FAKE_HARDWARE=1 the sensor is only pretended.
"""

import logging
import signal
import threading

from features.distance.driver import Sonar
from features.distance.fake_driver import FakeSonar
from features.distance.mqtt import SonarMqtt
from shared.bus import Bus
from shared.hardware import is_fake

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [distance] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)


def main() -> int:
    stop = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())

    sensor = FakeSonar() if is_fake() else Sonar()
    bus = Bus("distance")
    feature = SonarMqtt(bus, sensor)
    failed = threading.Event()

    def read():
        try:
            while not stop.is_set():
                feature.read_once()
        except Exception:  # noqa: BLE001
            # End the process: the others learn that the sensor is offline and
            # systemd starts it again.
            log.exception("the sensor cannot be read")
            failed.set()
            stop.set()

    feature.start()
    threading.Thread(target=read, daemon=True).start()
    log.info("started%s", " with a pretend sensor" if is_fake() else "")
    stop.wait()
    bus.stop()
    log.info("stopped")
    return 1 if failed.is_set() else 0


if __name__ == "__main__":
    raise SystemExit(main())
