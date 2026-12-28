"""Messages of the `camera` feature. No rules, those are in service.py."""

from features.camera.constants import DEV_MODES
from features.camera.service import Camera
from shared import topics
from shared.bus import Bus, BusError
from shared.hardware import is_fake


class CameraMqtt:
    def __init__(self, bus: Bus, capture):
        self.bus = bus
        self._capture = capture
        self.camera = Camera(capture, send_state=bus.state, send_event=bus.event,
                             call_later=bus.call_later)
        # The capture has its own thread, everything else is on that of the bus.
        capture.on_face = lambda profile_id: bus.call_soon(self.camera.face_seen, profile_id)
        capture.on_fingers = lambda count: bus.call_soon(self.camera.fingers_seen, count)
        capture.on_open = lambda: bus.call_soon(self.camera.report)
        bus.on_config(capture.set_settings)
        bus.on(topics.state("presence"), self._on_presence)
        bus.on_command("mode", self._on_mode)
        if is_fake():
            bus.on_command("pretend", self._on_pretend)

    def start(self) -> None:
        self.camera.report()
        self.bus.start()
        self._capture.start()

    def stop(self) -> None:
        self._capture.stop()
        self.bus.stop()

    def _on_presence(self, _topic: str, payload: dict) -> None:
        self.camera.set_present(payload.get("present") is True)

    def _on_mode(self, payload: dict) -> None:
        mode = payload.get("mode")
        if mode is not None and mode not in DEV_MODES:
            raise BusError("invalidInput")
        self.camera.set_dev_mode(mode)

    def _on_pretend(self, payload: dict) -> None:
        """Fingers for a computer that cannot count them."""
        self.camera.fingers_seen(int(payload.get("fingers", 0)))
