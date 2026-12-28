"""The live picture for dev mode: the last frame as a JPEG."""

import logging
import threading

from features.camera.constants import JPEG_QUALITY

log = logging.getLogger(__name__)


class Picture:
    """Frames are encoded only while somebody watches."""

    def __init__(self):
        self._changed = threading.Condition()
        self._jpeg = None
        self._number = 0
        self._watchers = 0
        self._encode = None

    @property
    def is_watched(self) -> bool:
        return self._watchers > 0

    def show(self, frame, boxes: list) -> None:
        """An RGB frame with rectangles around faces."""
        import cv2
        if boxes:
            frame = frame.copy()        # the original can still be a photo
            for top, right, bottom, left in boxes:
                cv2.rectangle(frame, (left, top), (right, bottom), (255, 195, 77), 2)
        self._encode = self._encode or _encoder()
        self.write(self._encode(frame))

    def write(self, jpeg: bytes) -> None:
        with self._changed:
            self._jpeg = jpeg
            self._number += 1
            self._changed.notify_all()

    def watch(self):
        """Every new picture, None when none comes for a while."""
        with self._changed:
            self._watchers += 1
            seen = self._number
        try:
            while True:
                with self._changed:
                    came = self._changed.wait_for(lambda: self._number != seen, 5)
                    seen, jpeg = self._number, self._jpeg
                yield jpeg if came else None
        finally:
            with self._changed:
                self._watchers -= 1


def _encoder():
    """TurboJPEG is several times faster on the mirror."""
    try:
        from turbojpeg import TJPF_RGB, TurboJPEG
        turbo = TurboJPEG()
        return lambda frame: turbo.encode(frame, quality=JPEG_QUALITY,
                                          pixel_format=TJPF_RGB)
    except (ImportError, RuntimeError, OSError):
        import cv2
        log.info("TurboJPEG is not available, using OpenCV")
        return lambda frame: cv2.imencode(
            ".jpg", cv2.cvtColor(frame, cv2.COLOR_RGB2BGR),
            [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])[1].tobytes()
