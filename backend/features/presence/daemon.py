"""presence daemon — combines radar + distance into one global presence
verdict. No HTTP, no RPC: two subscriptions in, one retained publish out.
See combiner.py for the decision logic.
"""

import logging
import os
import sys
import threading
import signal

sys.path.insert(0, os.path.normpath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")))

from shared.mqtt_client import MqttClient  # noqa: E402

from features.presence import constants  # noqa: E402
from features.presence.combiner import PresenceCombiner  # noqa: E402

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s presence: %(message)s")
log = logging.getLogger("presence")


def main() -> int:
    combiner = PresenceCombiner()
    client = MqttClient("presence_daemon")

    def on_radar(_topic: str, payload: str) -> None:
        verdict = combiner.on_radar(payload.strip())
        if verdict:
            log.info("radar=%s -> global presence=%s", payload.strip(), verdict)
            client.publish(constants.GLOBAL_PRESENCE, verdict, retain=True)

    def on_distance(_topic: str, payload: str) -> None:
        verdict = combiner.on_distance(payload.strip())
        if verdict:
            log.info("distance=%s -> global presence=%s", payload.strip(), verdict)
            client.publish(constants.GLOBAL_PRESENCE, verdict, retain=True)

    client.subscribe(constants.RADAR_PRESENCE, on_radar)
    client.subscribe(constants.DISTANCE_PRESENCE, on_distance)
    client.start()
    log.info("combining %s + %s -> %s", constants.RADAR_PRESENCE,
             constants.DISTANCE_PRESENCE, constants.GLOBAL_PRESENCE)

    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_a: stop.set())
    stop.wait()
    log.info("shutting down")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
