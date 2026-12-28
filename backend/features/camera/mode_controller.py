"""Decides what the camera does. No camera, no messages, no time.

    idle ── somebody comes ──> face ── nobody known ──> gesture
      ^                         │  ^                      │
      │<────── recognized ──────┘  └───── two fingers ────┘
      └<──────────── the person leaves, from anywhere

Dev mode stops all of this until it is switched off. What presence said
meanwhile is remembered.
"""

from features.camera.constants import FACE, GESTURE, IDLE, SEARCH_AGAIN_FINGERS


class CameraModeController:
    def __init__(self):
        self.mode = IDLE
        self.presence_driven = True
        self._present = False
        # Two fingers count once. The hand has to go down before they count
        # again, otherwise a raised hand would search forever.
        self._hand_was_down = True

    def set_present(self, present: bool) -> bool:
        """Every function returns whether the mode has changed."""
        if present == self._present:
            return False
        self._present = present
        if not present:
            self._hand_was_down = True
        if not self.presence_driven:
            return False
        return self._change(FACE if present else IDLE)

    def face_found(self) -> bool:
        return self._is_driven_in(FACE) and self._change(IDLE)

    def face_window_over(self) -> bool:
        return self._is_driven_in(FACE) and self._change(GESTURE)

    def fingers_shown(self, count: int) -> bool:
        if count == 0:
            self._hand_was_down = True
        if count != SEARCH_AGAIN_FINGERS or not self._hand_was_down:
            return False
        self._hand_was_down = False
        return self._is_driven_in(GESTURE) and self._change(FACE)

    def set_dev_mode(self, mode: str | None) -> bool:
        """None is back to normal. Somebody can be standing there already."""
        if mode is None and self.presence_driven:
            return False        # it was not on
        self.presence_driven = mode is None
        if mode is None:
            mode = FACE if self._present else IDLE
        return self._change(mode)

    def _is_driven_in(self, mode: str) -> bool:
        """A result can come late, when the mode is already different."""
        return self.presence_driven and self.mode == mode

    def _change(self, mode: str) -> bool:
        changed, self.mode = mode != self.mode, mode
        return changed
