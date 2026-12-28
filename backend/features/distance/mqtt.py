"""Messages of the `distance` feature. No rules, those are in service.py."""

from features.distance.service import DistanceService
from shared.bus import Bus, is_active
from shared.hardware import is_fake


class SonarMqtt:
    def __init__(self, bus: Bus, sensor):
        self.bus = bus
        self._sensor = sensor
        self.distance = DistanceService(bus.state, bus.stream)
        bus.on_config(self.distance.set_settings)
        bus.on_command("active", lambda p: self.distance.set_active(is_active(p)))
        bus.on_command("stream", lambda p: self.distance.set_stream(is_active(p)))
        if is_fake():
            bus.on_command("pretend", self._on_pretend)

    def start(self) -> None:
        self.distance.report()
        self.bus.start()

    def read_once(self) -> None:
        """Wait for the sensor, on its own thread."""
        self.bus.call_soon(self.distance.take, self._sensor.read_cm())

    def _on_pretend(self, payload: dict) -> None:
        self._sensor.cm = payload.get("cm")
