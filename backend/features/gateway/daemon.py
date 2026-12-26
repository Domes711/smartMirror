#!/usr/bin/env python3
"""Entrypoint of the gateway: `python3 -m features.gateway.daemon`.

Rules are in service.py, the broker side in mqtt.py, the app side in http.py.
GATEWAY_HOST and GATEWAY_PORT say where it listens.
"""

import logging
import os
import signal
import threading

from features.gateway.constants import DEFAULT_HOST, DEFAULT_PORT
from features.gateway.http import make_server
from features.gateway.mqtt import GatewayMqtt
from features.gateway.service import Live
from shared.bus import Bus

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [gateway] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)


def main() -> int:
    stop = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())

    host = os.environ.get("GATEWAY_HOST", DEFAULT_HOST)
    port = int(os.environ.get("GATEWAY_PORT", DEFAULT_PORT))
    bus = Bus("gateway")
    gateway = GatewayMqtt(bus, Live())
    server = make_server(host, port, gateway)
    gateway.start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log.info("listening on http://%s:%d", host, port)
    stop.wait()
    gateway.live.close_all()
    server.shutdown()
    bus.stop()
    log.info("stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
