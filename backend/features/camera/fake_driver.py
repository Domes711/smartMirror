"""The webcam of the computer, used instead of driver.py during development
with MIRROR_FAKE_HARDWARE=1. Faces are really recognized in it. Settings of the
picture have no effect, a webcam does not have them.
"""

import json
import logging
import os
import subprocess

log = logging.getLogger(__name__)


class Webcam:
    uses_rotation = False       # it is not mounted upside down

    @staticmethod
    def ask_permission() -> None:
        """macOS asks for the camera only when the main thread wants it. The
        light flashes for a moment."""
        import cv2
        cv2.VideoCapture(webcam_index()).release()

    def __init__(self, width: int, height: int):
        import cv2
        self._cv2 = cv2
        index = webcam_index()
        self._camera = cv2.VideoCapture(index)
        if not self._camera.isOpened():
            raise OSError(f"webcam {index} cannot be opened, does the terminal "
                          "have the permission for the camera?")
        self._camera.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self._camera.set(cv2.CAP_PROP_FRAME_HEIGHT, height)

    def read(self):
        ok, frame = self._camera.read()
        if not ok:
            raise OSError("the webcam gives no picture")
        return self._cv2.cvtColor(frame, self._cv2.COLOR_BGR2RGB)

    def apply(self, settings: dict) -> None:
        pass

    def close(self) -> None:
        self._camera.release()


def webcam_index() -> int:
    """The number OpenCV has for the camera of the computer. Looked up every
    time: an iPhone nearby offers itself as a camera too, comes and goes, and
    moves the numbers. MIRROR_WEBCAM_INDEX chooses another one."""
    chosen = os.environ.get("MIRROR_WEBCAM_INDEX")
    if chosen:
        return int(chosen)
    try:
        result = subprocess.run(["system_profiler", "-json", "SPCameraDataType"],
                                capture_output=True, text=True, timeout=10)
        cameras = json.loads(result.stdout)["SPCameraDataType"]
        # OpenCV numbers them in this order.
        cameras.sort(key=lambda c: c["spcamera_unique-id"])
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        return 0
    if not cameras:
        return 0

    def rank(index: int) -> tuple:
        kind = f"{cameras[index]['_name']} {cameras[index].get('spcamera_model-id', '')}"
        return "FaceTime" in kind, "iPhone" not in kind and "iPad" not in kind, -index
    best = max(range(len(cameras)), key=rank)
    log.info("using the camera %s", cameras[best]["_name"])
    return best
