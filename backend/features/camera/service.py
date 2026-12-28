"""Rules of the `camera` feature: who is at the mirror and what they show.

Called by mqtt.py, controls capture.py. Knows nothing about MQTT. All
functions must be called from one thread.
"""

import logging

from features.camera.constants import (
    DEV_TIMEOUT_S, FACE, FACE_WINDOW_S, GESTURE, LEARN,
)
from features.camera.mode_controller import CameraModeController

log = logging.getLogger(__name__)


class Camera:
    def __init__(self, capture, send_state, send_event, call_later):
        """call_later is that of Bus."""
        self._capture = capture
        self._send_state = send_state
        self._send_event = send_event
        self._call_later = call_later
        self._controller = CameraModeController()
        self._timer = None          # end of the search, or of dev mode
        self._profile_id = None     # whom it sees right now
        self._fingers = None
        self._reported = None

    def report(self) -> None:
        state = {
            "mode": self._controller.mode,
            "cameraOpen": self._capture.is_open,
            "presenceDriven": self._controller.presence_driven,
            "fps": round(self._capture.fps),
            "detectedProfileId": self._profile_id,
            "fingerCount": self._fingers,
        }
        if state != self._reported:
            self._reported = state
            self._send_state(state)

    # ----------------------------------------------------------------------- #
    # what the others want
    # ----------------------------------------------------------------------- #
    def set_present(self, present: bool) -> None:
        if self._controller.set_present(present):
            self._mode_changed()

    def set_dev_mode(self, mode: str | None) -> None:
        """Has to be repeated. A closed app must not leave it on."""
        if self._controller.set_dev_mode(mode):
            self._mode_changed()
        elif not self._controller.presence_driven:
            self._start_timer(DEV_TIMEOUT_S, self._dev_mode_over)
        self.report()

    # ----------------------------------------------------------------------- #
    # what the camera sees
    # ----------------------------------------------------------------------- #
    def face_seen(self, profile_id: int | None) -> None:
        """After every search in a picture. None is nobody known."""
        if self._controller.presence_driven:
            if profile_id is not None and self._controller.face_found():
                log.info("recognized profile %d", profile_id)
                self._send_event("recognition", {"profileId": profile_id})
                self._mode_changed()
        elif self._controller.mode == LEARN and profile_id != self._profile_id:
            self._profile_id = profile_id
            # Only somebody known. Nobody would show the default profile on
            # the mirror whenever the developer turns the head.
            if profile_id is not None:
                self._send_event("recognition", {"profileId": profile_id})
            self.report()

    def fingers_seen(self, count: int) -> None:
        """When the number of fingers changes, 0 is no hand."""
        if self._controller.mode != GESTURE:
            return
        if count > 0:
            self._send_event("gesture", {"fingers": count})
        if self._controller.fingers_shown(count):
            self._mode_changed()
        elif not self._controller.presence_driven:
            self._fingers = count or None
            self.report()

    # ----------------------------------------------------------------------- #
    # time
    # ----------------------------------------------------------------------- #
    def _face_window_over(self) -> None:
        if self._controller.face_window_over():
            log.info("nobody known within %d s", FACE_WINDOW_S)
            self._send_event("recognition", {"profileId": None})
            self._mode_changed()

    def _dev_mode_over(self) -> None:
        log.info("dev mode was not renewed")
        self.set_dev_mode(None)

    def _start_timer(self, seconds: float, function) -> None:
        self._stop_timer()
        self._timer = self._call_later(seconds, function)

    def _stop_timer(self) -> None:
        if self._timer:
            self._timer.cancel()
            self._timer = None

    def _mode_changed(self) -> None:
        self._stop_timer()
        self._profile_id = self._fingers = None
        self._capture.set_mode(self._controller.mode)
        if not self._controller.presence_driven:
            self._start_timer(DEV_TIMEOUT_S, self._dev_mode_over)
        elif self._controller.mode == FACE:
            self._start_timer(FACE_WINDOW_S, self._face_window_over)
        self.report()
