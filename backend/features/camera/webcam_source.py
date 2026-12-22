"""A plain USB/laptop webcam as a drop-in stand-in for Picamera2, for local
dev on a machine with no Raspberry Pi camera.

Picks up the same calls supervisor.py already makes on `self.picam`
(`capture_array()`, `start()`, `stop()`, `close()`, `camera_controls`,
`set_controls()`) so supervisor.py's capture loop, mode transitions and
face/gesture overlays run completely unmodified — only `_ensure_camera()`
picks which class to instantiate, selected by `MIRROR_CAMERA_SOURCE`
("picamera2", the default, or "webcam").

`camera_controls` is deliberately empty: a webcam exposes no libcamera
sensor controls, and supervisor.py's `_build_picamera_controls()` already
treats an empty dict as "nothing advertised, send everything" — but
`set_controls()` here is a no-op, since there is no libcamera device to send
it to. Brightness/contrast/etc. sliders in the dev console simply have no
visible effect on a webcam feed, same as a Pi sensor that doesn't advertise
a given control.
"""

import logging

log = logging.getLogger("camera.webcam_source")

camera_controls = {}  # class-level sentinel read as an empty dict by callers


class WebcamSource:
    def __init__(self, index: int, width: int, height: int):
        import cv2
        self._cv2 = cv2
        self.camera_controls = {}
        self.cap = cv2.VideoCapture(index)
        if not self.cap.isOpened():
            raise RuntimeError(f"could not open webcam at index {index}")
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)

    def capture_array(self):
        ok, frame = self.cap.read()
        if not ok or frame is None:
            raise RuntimeError("webcam read failed")
        # OpenCV reads BGR; supervisor.py's whole pipeline (face_recognition,
        # mediapipe, the RGB888-formatted Picamera2 path it was built for)
        # expects RGB, so convert once right here rather than special-casing
        # every downstream consumer.
        return self._cv2.cvtColor(frame, self._cv2.COLOR_BGR2RGB)

    def start(self) -> None:
        pass  # VideoCapture has no separate start/stop; __init__ already opened it

    def stop(self) -> None:
        pass  # keep the device open — _ensure_camera()/_pause_capture() just
              # toggle capture_thread; re-opening cv2.VideoCapture on every
              # idle<->face flip would be slow and some webcams re-init badly

    def close(self) -> None:
        self.cap.release()

    def set_controls(self, _controls: dict) -> None:
        pass  # no libcamera device to apply sensor controls to
