#!/usr/bin/env python3
"""Entrypoint of the `camera` feature: `python3 -m features.camera.daemon`.

Rules are in service.py, messages in mqtt.py, reading the camera in capture.py.
With MIRROR_FAKE_HARDWARE=1 the webcam is used. CAMERA_PORT is the port of the
live picture.
"""

import logging
import os
import signal
import threading

from features.camera.capture import Capture
from features.camera.constants import DEFAULT_PORT, HOST
from features.camera.driver import PiCamera
from features.camera.fake_driver import Webcam
from features.camera.gestures import HandDetector
from features.camera.http import make_server
from features.camera.mqtt import CameraMqtt
from features.camera.photos import Photos
from features.camera.picture import Picture
from features.camera.recognition import FaceRecognizer
from shared import paths
from shared.bus import Bus
from shared.hardware import is_fake

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [camera] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)


def main() -> int:
    stop = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())

    if is_fake():
        Webcam.ask_permission()
    picture = Picture()
    capture = Capture(Webcam if is_fake() else PiCamera,
                      FaceRecognizer(paths.ENCODINGS_PATH), HandDetector(), picture,
                      keep_open=not is_fake())
    camera = CameraMqtt(Bus("camera"), capture, Photos(paths.DATASET_DIR),
                        paths.ENCODINGS_PATH)
    server = make_server(HOST, int(os.environ.get("CAMERA_PORT", DEFAULT_PORT)), picture)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    camera.start()
    log.info("started%s", " with a webcam" if is_fake() else "")
    stop.wait()
    camera.stop()
    server.shutdown()
    log.info("stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
