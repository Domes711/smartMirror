"""Messages of the `speaker` feature. No rules, those are in service.py."""

from features.speaker.service import Speaker
from shared.bus import Bus


class SpeakerMqtt:
    def __init__(self, bus: Bus, driver):
        self.bus = bus
        self.speaker = Speaker(driver, bus.state)
        bus.on_config(self.speaker.set_settings)

    def start(self) -> None:
        self.speaker.report()
        self.bus.start()
