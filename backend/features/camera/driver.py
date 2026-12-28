"""The camera of the mirror, through picamera2. The only place that opens it."""

import logging

log = logging.getLogger(__name__)

AWB_MODES = ("Auto", "Incandescent", "Tungsten", "Fluorescent", "Indoor",
             "Daylight", "Cloudy", "Custom")
NOISE_REDUCTIONS = ("Off", "Fast", "HighQuality", "Minimal")


class PiCamera:
    # The camera is mounted upside down, so the settings turn the picture.
    uses_rotation = True

    def __init__(self, width: int, height: int):
        from picamera2 import Picamera2     # only on the mirror
        self._camera = Picamera2()
        try:
            self._camera.configure(self._camera.create_preview_configuration(
                main={"size": (width, height), "format": "RGB888"}))
            self._camera.start()
        except Exception:
            self._camera.close()
            raise

    def read(self):
        """One frame, RGB."""
        return self._camera.capture_array()

    def apply(self, settings: dict) -> None:
        controls = controls_from(settings, self._camera.camera_controls)
        try:
            self._camera.set_controls(controls)
        except Exception as e:  # noqa: BLE001
            # A wrong value must not take the camera away from everybody.
            log.warning("the picture settings were refused: %s", e)

    def close(self) -> None:
        self._camera.stop()
        self._camera.close()


def controls_from(settings: dict, available) -> dict:
    """Our settings as controls of libcamera. Those the camera does not have
    are left out, and so are those left to it (null)."""
    controls = {
        "Brightness": settings["brightness"],
        "Contrast": settings["contrast"],
        "Saturation": settings["saturation"],
        "Sharpness": settings["sharpness"],
        "AeEnable": settings["autoExposure"],
        # Switches to manual exposure by itself.
        "ExposureTime": settings["exposureTimeUs"],
        "ExposureValue": settings["exposureValue"],
        "AwbEnable": settings["autoWhiteBalance"],
        "AnalogueGain": (None if settings["analogueGain"] is None
                         else max(1.0, settings["analogueGain"])),
    }
    if settings["awbMode"] in AWB_MODES and "AwbMode" in available:
        from libcamera import controls as libcamera
        controls["AwbMode"] = getattr(libcamera.AwbModeEnum, settings["awbMode"])
    if (settings["noiseReduction"] in NOISE_REDUCTIONS
            and "NoiseReductionMode" in available):
        from libcamera import controls as libcamera
        controls["NoiseReductionMode"] = getattr(
            libcamera.draft.NoiseReductionModeEnum, settings["noiseReduction"])
    return {name: value for name, value in controls.items()
            if value is not None and name in available}
