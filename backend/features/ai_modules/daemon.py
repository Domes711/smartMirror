#!/usr/bin/env python3
"""Entrypoint of the `ai_modules` feature: `python3 -m
features.ai_modules.daemon`.

Rules are in service.py and setup_chat.py, messages in mqtt.py, the agent in
agent.py.
"""

import logging
import signal
import threading

from features.ai_modules.agent import Agent
from features.ai_modules.mqtt import AiModulesMqtt
from shared.bus import Bus

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [ai_modules] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)


def main() -> int:
    stop = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())

    bus = Bus("ai_modules")
    feature = AiModulesMqtt(bus, Agent())
    feature.start()
    log.info("started")
    stop.wait()
    feature.stop()
    log.info("stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
