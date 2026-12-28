"""Rules of the `distance` feature: averaging and whether somebody is near.

Called by mqtt.py. Knows nothing about MQTT or GPIO. All functions must be
called from one thread.
"""

import logging
import time

from features.distance.constants import DEFAULTS, STREAM_TIMEOUT_S

log = logging.getLogger(__name__)


class DistanceService:
    def __init__(self, send_state, send_stream):
        self._send_state = send_state
        self._send_stream = send_stream
        self._settings = dict(DEFAULTS)
        self._active = True
        self._present = False
        self._far_in_a_row = 0
        self._samples = []
        self._window_end = None
        self._stream_until = 0.0

    def report(self) -> None:
        self._send_state({"active": self._active, "present": self._present})

    def set_settings(self, settings: dict) -> None:
        self._settings = {**DEFAULTS, **settings}

    def set_active(self, active: bool) -> None:
        self._active, self._present = active, False
        self._samples, self._window_end = [], None
        self.report()

    def set_stream(self, active: bool) -> None:
        """Live data. The app has to ask again and again, a closed one must
        not leave it running."""
        self._stream_until = _now() + STREAM_TIMEOUT_S if active else 0.0

    def take(self, cm: float | None) -> None:
        """One measurement. Only the average of a whole window counts, single
        ones jump around."""
        if not self._active:
            return
        now = _now()
        if self._window_end is None:
            self._window_end = now + self._settings["avgWindowMs"] / 1000
        # Zero or too far is a badly measured echo.
        if cm is not None and 0 < cm <= self._settings["maxRangeCm"]:
            self._samples.append(cm)
        if now < self._window_end:
            return
        average = (round(sum(self._samples) / len(self._samples), 1)
                   if self._samples else None)
        self._samples, self._window_end = [], None
        self._decide(average)
        if now < self._stream_until:
            self._send_stream({"cm": average})

    def _decide(self, cm: float | None) -> None:
        """Coming counts at once, leaving only after several measurements."""
        was_present = self._present
        if cm is not None and cm <= self._settings["warnCm"]:
            self._present, self._far_in_a_row = True, 0
        else:
            self._far_in_a_row += 1
            if self._far_in_a_row >= self._settings["absentAfterN"]:
                self._present = False
        if self._present != was_present:
            log.info("somebody %s", "came" if self._present else "left")
            self.report()


def _now() -> float:
    return time.monotonic()
