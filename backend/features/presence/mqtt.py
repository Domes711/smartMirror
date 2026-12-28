"""Messages of the `presence` feature. The decision is in combiner.py."""

import logging

from features.presence.combiner import SENSORS, PresenceCombiner
from shared import topics
from shared.bus import Bus

log = logging.getLogger(__name__)


class PresenceMqtt:
    def __init__(self, bus: Bus):
        self.bus = bus
        self._combiner = PresenceCombiner()
        self._sent = False
        for sensor in SENSORS:
            bus.on(topics.online(sensor), self._on_online)
            bus.on(topics.state(sensor), self._on_state)

    def start(self) -> None:
        self.bus.state({"present": False})
        self.bus.start()

    def _on_online(self, topic: str, payload: dict) -> None:
        self._combiner.set_online(topics.feature(topic), payload.get("online") is True)
        self._send_change()

    def _on_state(self, topic: str, payload: dict) -> None:
        self._combiner.set_state(topics.feature(topic), payload.get("active") is True,
                                 payload.get("present") is True)
        self._send_change()

    def _send_change(self) -> None:
        present = self._combiner.is_present
        if present != self._sent:
            self._sent = present
            log.info("somebody %s", "is at the mirror" if present else "left")
            self.bus.state({"present": present})
