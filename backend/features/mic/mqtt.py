"""Messages of the `mic` feature. No rules, those are in service.py."""

import base64
import logging
import math
import subprocess

from features.mic.constants import MAX_RECORDING_S
from features.mic.service import Mic
from shared.bus import Bus, BusError, is_active

log = logging.getLogger(__name__)


class MicMqtt:
    def __init__(self, bus: Bus, driver):
        self.bus = bus
        self.mic = Mic(driver, bus.state)
        bus.on_config(self.mic.set_settings)
        bus.on_command("active", lambda p: self.mic.set_active(is_active(p)))
        bus.on_command("record", self._on_record, own_thread=True)

    def start(self) -> None:
        self.mic.start()
        self.bus.start()

    def _on_record(self, payload: dict) -> dict:
        seconds = payload.get("seconds")
        if (not isinstance(seconds, (int, float)) or isinstance(seconds, bool)
                or not 0 < seconds <= MAX_RECORDING_S):
            raise BusError("invalidInput")
        if not self.bus.call_and_wait(self.mic.begin_recording):
            log.warning("somebody is already recording")
            raise BusError("failed")
        try:
            wav = self.mic.record(math.ceil(seconds))
        except (OSError, subprocess.SubprocessError) as e:
            log.error("the recording failed: %s", e)
            raise BusError("failed") from None
        finally:
            self.bus.call_and_wait(self.mic.end_recording)
        return {"type": "audio/wav", "data": base64.b64encode(wav).decode()}
