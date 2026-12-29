"""The gateway and the broker: collects messages for the apps and sends their
commands."""

import base64

from features.gateway import service
from features.gateway.constants import ALLOWED, INTERNAL, LIVE
from shared import topics
from shared.bus import Bus, BusError


class GatewayMqtt:
    def __init__(self, bus: Bus, live: service.Live):
        self.bus = bus
        self.live = live
        for pattern in LIVE:
            bus.on(pattern, live.take)
        bus.on_lost(live.forget)
        for table in (ALLOWED, INTERNAL):
            for feature, commands in table.items():
                bus.uses(feature, *(c for c in commands if topics.is_request(feature, c)))

    def start(self) -> None:
        self.bus.start()

    def send(self, feature: str, command: str, payload: dict) -> dict | None:
        """The result, or None for a command without one. Raises BusError."""
        if not service.is_allowed(feature, command):
            raise BusError("notFound")
        if "requestId" in payload:      # the gateway makes its own
            raise BusError("invalidInput")
        return self._send(feature, command, payload)

    def photo(self, photo_id: str) -> tuple[str, bytes]:
        """Type and content. Raises BusError."""
        return self._file("camera", "photo-get", {"photoId": photo_id})

    def module_file(self, session_id: str, path: str) -> tuple[str, bytes]:
        """A file of the preview in the AI workshop."""
        if not session_id.isascii() or not session_id.isdigit():
            raise BusError("notFound")
        return self._file("ai_modules", "file-get", {
            "sessionId": int(session_id), "path": path})

    def _file(self, feature: str, command: str, payload: dict) -> tuple[str, bytes]:
        result = self._send(feature, command, payload)
        return result["type"], base64.b64decode(result["data"])

    def _send(self, feature: str, command: str, payload: dict) -> dict | None:
        # At once, without waiting for an answer that cannot come.
        if not self.live.is_online(feature):
            raise BusError("offline")
        if topics.is_request(feature, command):
            return self.bus.request(feature, command, payload,
                                    service.timeout_of(feature, command, payload))
        self.bus.command(feature, command, payload)
        return None
