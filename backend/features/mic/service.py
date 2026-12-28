"""Rules of the `mic` feature: when the assistant listens and a test recording.

Called by mqtt.py, calls the driver. Knows nothing about MQTT. All functions
must be called from one thread, except for record().
"""

import logging
import time

from features.mic.constants import DEFAULTS

log = logging.getLogger(__name__)

SATELLITE_SETTINGS = ("device", "satelliteName", "wakeWord")


class Mic:
    def __init__(self, driver, send_state):
        self._driver = driver
        self._send_state = send_state
        self._settings = dict(DEFAULTS)
        self._used = {}             # settings the devices already have
        self._wanted = True         # whether the assistant should listen
        self._reported = None       # the last state that was sent
        self._recording = False

    def start(self) -> None:
        """The satellite is not started by the system, so that nobody else
        holds the microphone."""
        self._switch()

    def set_active(self, active: bool) -> None:
        self._wanted = active
        # Otherwise it is decided when the recording ends.
        if not self._recording:
            self._switch()

    def _switch(self) -> None:
        if self._driver.is_listening() != self._wanted:
            self._driver.set_listening(self._wanted)
        listening = self._driver.is_listening()
        if listening != self._reported:
            self._reported = listening
            self._send_state({"active": listening})

    def set_settings(self, settings: dict) -> None:
        self._settings = {**DEFAULTS, **settings}
        if self._changed("device", "inputGain"):
            self._driver.set_gain(self._settings["device"], self._settings["inputGain"])
        if self._changed(*SATELLITE_SETTINGS):
            self._driver.apply_satellite(*(self._settings[k] for k in SATELLITE_SETTINGS))
        self._used = self._settings

    def _changed(self, *keys: str) -> bool:
        return any(self._used.get(k) != self._settings[k] for k in keys)

    # ----------------------------------------------------------------------- #
    # test recording
    # ----------------------------------------------------------------------- #
    def begin_recording(self) -> bool:
        """Take the microphone from the assistant. False when somebody is
        already recording."""
        if self._recording:
            return False
        self._recording = True
        if self._driver.is_listening():
            self._driver.set_listening(False)
        return True

    def record(self, seconds: int) -> bytes:
        """Takes as long as the recording, so it runs on its own thread."""
        time.sleep(self._driver.RELEASE_WAIT_S)
        return self._driver.record(self._settings["device"], seconds)

    def end_recording(self) -> None:
        """Always, also after an error. Gives the microphone back, unless the
        assistant was switched off meanwhile."""
        self._recording = False
        self._switch()
