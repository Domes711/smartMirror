"""The gateway and the broker: collects messages for the apps and sends their
commands."""

from features.gateway import service
from features.gateway.constants import ALLOWED, LIVE
from shared import topics
from shared.bus import Bus, BusError


class GatewayMqtt:
    def __init__(self, bus: Bus, live: service.Live):
        self.bus = bus
        self.live = live
        for pattern in LIVE:
            bus.on(pattern, live.take)
        bus.on_lost(live.forget)
        for feature, commands in ALLOWED.items():
            bus.uses(feature, *(c for c in commands if topics.is_request(feature, c)))

    def start(self) -> None:
        self.bus.start()

    def send(self, feature: str, command: str, payload: dict) -> dict | None:
        """The result, or None for a command without one. Raises BusError."""
        if not service.is_allowed(feature, command):
            raise BusError("notFound")
        if "requestId" in payload:      # the gateway makes its own
            raise BusError("invalidInput")
        # At once, without waiting for an answer that cannot come.
        if not self.live.is_online(feature):
            raise BusError("offline")
        if topics.is_request(feature, command):
            return self.bus.request(feature, command, payload,
                                    service.timeout_of(feature, command, payload))
        self.bus.command(feature, command, payload)
        return None
