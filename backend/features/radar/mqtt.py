"""Messages of the `radar` feature. No rules, those are in service.py."""

import logging

from features.radar.service import CALIBRATIONS, RadarService
from shared.bus import Bus, BusError, is_active
from shared.hardware import is_fake

log = logging.getLogger(__name__)


class RadarMqtt:
    def __init__(self, bus: Bus, sensor):
        self.bus = bus
        self._sensor = sensor
        self.radar = RadarService(bus.state, bus.stream, self._save)
        bus.on_config(self.radar.set_settings)
        bus.on_command("active", lambda p: self.radar.set_active(is_active(p)))
        bus.on_command("stream", lambda p: self.radar.set_stream(is_active(p)))
        bus.on_command("calibrate", self._on_calibrate)
        bus.uses("data", "config-save")
        if is_fake():
            bus.on_command("pretend", self._on_pretend)

    def start(self) -> None:
        self.radar.report()
        self.bus.start()

    def read_once(self) -> None:
        """Wait for the sensor, on its own thread."""
        self.bus.call_soon(self.radar.take, self._sensor.read_targets())

    def _on_calibrate(self, payload: dict) -> None:
        if payload.get("action") not in CALIBRATIONS:
            raise BusError("invalidInput")
        if not self.radar.calibrate(payload["action"]):
            raise BusError("notFound")

    def _save(self, values: dict) -> None:
        def save_calibration():
            try:
                self.bus.request("data", "config-save",
                                 {"device": "radar", "values": values})
            except BusError as e:
                log.warning("the calibration was not saved: %s", e.code)
        self.bus.run_aside(save_calibration)

    def _on_pretend(self, payload: dict) -> None:
        self._sensor.targets = [tuple(t) for t in payload.get("targets", [])]
