"""Messages of the `display` feature. No rules, those are in service.py."""

from features.display.service import Display
from shared import topics
from shared.bus import Bus, BusError


class DisplayMqtt:
    def __init__(self, bus: Bus, driver):
        self.bus = bus
        self.display = Display(driver, send_state=bus.state,
                               call_soon=bus.call_soon, call_later=bus.call_later)
        bus.on_config(self.display.set_settings)
        bus.on(topics.state("presence"), self._on_presence)
        bus.on_command("active", self._on_active)

    def start(self) -> None:
        self.display.start()
        self.bus.start()

    def _on_presence(self, _topic: str, payload: dict) -> None:
        self.display.set_present(payload.get("present") is True)

    def _on_active(self, payload: dict) -> None:
        if not isinstance(payload.get("active"), bool):
            raise BusError("invalidInput")
        self.display.set_active(payload["active"])
