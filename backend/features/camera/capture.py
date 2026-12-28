"""Reads the camera on its own thread and looks for what the mode needs.

Results are passed on through callbacks, what to do with them is decided in
service.py.
"""

import logging
import queue
import threading
import time

from features.camera.constants import (
    DEFAULTS, FACE, FACE_EVERY, GESTURE, GESTURE_EVERY, IDLE, LEARN,
    PHOTO_TIMEOUT_S, REOPEN_WAIT_S, RESOLUTIONS, WARM_UP_FRAMES,
)
from features.camera.gestures import SteadyCount

log = logging.getLogger(__name__)

ROTATIONS = {90: "ROTATE_90_CLOCKWISE", 180: "ROTATE_180",
             270: "ROTATE_90_COUNTERCLOCKWISE"}


class Capture:
    def __init__(self, open_camera, faces, hands, picture, keep_open: bool = True):
        """keep_open: the mirror keeps the camera open, so that the search for
        a face starts at once. A webcam would have its light on all the time,
        so it is opened only when it is needed."""
        self._open_camera = open_camera
        self._faces = faces
        self._hands = hands
        self._picture = picture
        self._keep_open = keep_open
        self.on_face = self.on_fingers = self.on_open = lambda *_: None
        self.is_open = False
        self.fps = 0.0
        self._mode = IDLE
        self._settings = dict(DEFAULTS)
        self._new_settings = False
        self._photo_wanted = False
        self._photo = queue.SimpleQueue()
        self._photo_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="capture")

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(5)

    def set_mode(self, mode: str) -> None:
        self._mode = mode

    def set_settings(self, settings: dict) -> None:
        self._settings = {**DEFAULTS, **settings}
        self._new_settings = True

    def take_photo(self):
        """The next frame, without anything drawn in it. Waits for it, so not
        from the thread of the bus. None when the camera does not work."""
        with self._photo_lock:
            while not self._photo.empty():      # one that came too late
                self._photo.get()
            self._photo_wanted = True
            try:
                return self._photo.get(timeout=PHOTO_TIMEOUT_S)
            except queue.Empty:
                return None
            finally:
                self._photo_wanted = False

    # ----------------------------------------------------------------------- #
    # on the thread of the camera
    # ----------------------------------------------------------------------- #
    def _run(self) -> None:
        for library in (self._faces, self._hands):
            try:
                library.prepare()
            except Exception as e:  # noqa: BLE001
                log.error("%s cannot be used: %s", type(library).__name__, e)
        while not self._stop.is_set():
            if not self._is_needed():
                self._stop.wait(0.1)
                continue
            try:
                self._use_camera()
            except Exception:  # noqa: BLE001
                log.exception("the camera failed, trying again in %d s", REOPEN_WAIT_S)
                self._stop.wait(REOPEN_WAIT_S)

    def _is_needed(self) -> bool:
        return (self._keep_open or self._mode != IDLE or self._picture.is_watched
                or self._photo_wanted)

    def _size(self) -> tuple[int, int]:
        size = (self._settings["resolutionWidth"], self._settings["resolutionHeight"])
        return size if size in RESOLUTIONS else RESOLUTIONS[0]

    def _use_camera(self) -> None:
        """Until it fails, is not needed, or needs a different size."""
        size = self._size()
        camera = self._open_camera(*size)
        try:
            self._set_open(True)
            self._new_settings = True
            fingers, number, boxes = SteadyCount(), 0, []
            finished = time.monotonic()
            while (not self._stop.is_set() and self._is_needed()
                   and self._size() == size):
                if self._new_settings:
                    self._new_settings = False
                    camera.apply(self._settings)
                frame = self._turned(camera, camera.read())
                number += 1
                # The first pictures after opening are dark.
                if self._photo_wanted and number > WARM_UP_FRAMES:
                    self._photo_wanted = False
                    self._photo.put(frame.copy())
                boxes = self._look(frame, number, boxes, fingers)
                if self._picture.is_watched:
                    self._picture.show(frame, boxes)
                finished = self._keep_rate(finished)
        finally:
            self.fps = 0.0
            try:
                camera.close()
            finally:
                self._set_open(False)

    def _look(self, frame, number: int, boxes: list, fingers: SteadyCount) -> list:
        """Search the frame for what the mode needs. Returns boxes of faces,
        the last ones when it was not searched."""
        mode = self._mode
        if mode in (FACE, LEARN):
            if number % FACE_EVERY:
                return boxes
            found = self._faces.find(frame, self._settings["recognitionTolerance"])
            known = [f.profile_id for f in found if f.profile_id is not None]
            self.on_face(known[0] if known else None)
            return [f.box for f in found]
        if mode == GESTURE and number % GESTURE_EVERY == 0:
            count = fingers.update(self._hands.count(frame))
            if count is not None:
                self.on_fingers(count)
        if mode == IDLE:
            fingers.reset()         # the next hand is of somebody else
        return []

    def _turned(self, camera, frame):
        name = ROTATIONS.get(self._settings["rotation"])
        if name is None or not camera.uses_rotation:
            return frame
        import cv2
        return cv2.rotate(frame, getattr(cv2, name))

    def _keep_rate(self, finished: float) -> float:
        """Not faster than the settings say. Returns the end of this frame."""
        interval = 1 / max(1, self._settings["framerate"])
        self._stop.wait(max(0.0, finished + interval - time.monotonic()))
        now = time.monotonic()
        self.fps = 0.9 * self.fps + 0.1 / max(now - finished, 0.001)
        return now

    def _set_open(self, is_open: bool) -> None:
        self.is_open = is_open
        log.info("the camera is %s", "open" if is_open else "closed")
        self.on_open()
