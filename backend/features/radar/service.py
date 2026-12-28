"""Rules of the `radar` feature: who is in front of the mirror, live data and
calibration.

Called by mqtt.py. Knows nothing about MQTT or the serial port. All functions
must be called from one thread.
"""

import logging
import time
from collections import deque

from features.radar import tracking
from features.radar.constants import (
    BACKGROUND_TIME_S, CALIBRATION_FRAMES, DEFAULTS, STREAM_INTERVAL_S, STREAM_TIMEOUT_S,
)

log = logging.getLogger(__name__)

CALIBRATIONS = ("center", "axis", "background")


class RadarService:
    def __init__(self, send_state, send_stream, save):
        """save(values) stores a calibration. It is used only when it comes
        back as new settings."""
        self._send_state = send_state
        self._send_stream = send_stream
        self._save = save
        self._settings = dict(DEFAULTS)
        self._active = True
        self._targets = []
        # Where the person closest to the center really was in the last frames.
        # Smoothed positions can be off by the whole deadband.
        self._measured_x = deque(maxlen=CALIBRATION_FRAMES)
        self._stream_until = 0.0
        self._streamed_at = 0.0
        self._background = None         # (end, points) while it is learned
        self._smoother = tracking.TargetSmoother(
            self._settings["alpha"], self._settings["deadbandMm"])
        self._tracker = tracking.PresenceTracker(
            self._settings["zone"], self._settings["enterFrames"])

    def report(self) -> None:
        self._send_state({"active": self._active, "present": self._tracker.is_present})

    def set_settings(self, settings: dict) -> None:
        before, self._settings = self._settings, {**DEFAULTS, **settings}
        if any(before[key] != self._settings[key] for key in ("xOffset", "invertX")):
            # The old positions are in the old coordinates.
            self._smoother.reset()
            self._measured_x.clear()
        self._smoother.alpha = self._settings["alpha"]
        self._smoother.deadband_mm = self._settings["deadbandMm"]
        self._tracker.zone = self._settings["zone"]
        self._tracker.enter_frames = self._settings["enterFrames"]

    def set_active(self, active: bool) -> None:
        self._active = active
        self._tracker.reset()
        self._smoother.reset()
        self._measured_x.clear()
        self._targets, self._background = [], None
        self.report()

    def set_stream(self, active: bool) -> None:
        """Live data. The app has to ask again and again, a closed one must
        not leave it running."""
        self._stream_until = _now() + STREAM_TIMEOUT_S if active else 0.0

    # ----------------------------------------------------------------------- #
    # one frame of the sensor
    # ----------------------------------------------------------------------- #
    def take(self, raw_targets: list) -> None:
        if not self._active:
            return
        now, s = _now(), self._settings
        seen = tracking.clean_targets(
            tracking.apply_axis(raw_targets, s["xOffset"], s["invertX"]),
            s["maxRangeMm"], s["minSpeed"])
        self._learn_background(seen, now)
        seen = tracking.drop_excluded(seen, s["exclusions"])
        self._remember_measured(seen)
        self._targets = self._smoother.update(seen)
        was_present = self._tracker.is_present
        if self._tracker.update(self._targets, now) != was_present:
            log.info("somebody %s", "left" if was_present else "came")
            self.report()
        if now < self._stream_until and now - self._streamed_at >= STREAM_INTERVAL_S:
            self._streamed_at = now
            self._send_stream({"targets": [list(t) for t in self._targets]})

    # ----------------------------------------------------------------------- #
    # calibration
    # ----------------------------------------------------------------------- #
    def calibrate(self, action: str) -> bool:
        """False when nobody stands in front of the radar and somebody has to."""
        if action == "background":
            self._background = (_now() + BACKGROUND_TIME_S, [])
            return True
        if not self._measured_x:
            return False
        offset = self._settings["xOffset"]
        x = sum(self._measured_x) / len(self._measured_x)
        match action:
            case "center":
                self._save({"xOffset": round(offset + x)})
            case "axis" if x < 0:
                # The person stands on the right, so left and right are
                # swapped. The center moves to the other side with them.
                self._save({"invertX": not self._settings["invertX"],
                            "xOffset": -offset})
        return True

    def _remember_measured(self, seen: list) -> None:
        target = tracking.nearest_to_center(seen)
        if target is None:
            self._measured_x.clear()
        else:
            self._measured_x.append(target[0])

    def _learn_background(self, seen: list, now: float) -> None:
        """What the radar sees in an empty room are ghosts."""
        if self._background is None:
            return
        end, points = self._background
        points += [(x, y) for x, y, _ in seen]
        if now >= end:
            self._background = None
            self._save({"exclusions": tracking.build_exclusions(points)})


def _now() -> float:
    return time.monotonic()
