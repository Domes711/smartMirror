#!/usr/bin/env python3
"""Entrypoint of the `scenes` feature: `python3 -m features.scenes.daemon`.

Rules are in service.py, messages in mqtt.py, files for the mirror in
codegen.py.
"""

import logging
import signal
import threading

from features.scenes.mqtt import ScenesMqtt
from shared import systemctl
from shared.bus import Bus

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [scenes] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)


def restart_mirror() -> bool:
    result = systemctl.pm2_restart()
    if not result["ok"]:
        log.error("pm2: %s", result["output"])
    return result["ok"]


def main() -> int:
    stop = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())

    bus = Bus("scenes")
    ScenesMqtt(bus, restart_mirror).start()
    log.info("started")
    stop.wait()
    bus.stop()
    log.info("stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
