"""Camera arbiter: the single authority over the exclusive RPi camera, and
the only process that ever opens it — there is no second recognition
process to hand the device off to any more (see REFACTOR notes below).

Modes:

    idle      camera open, capture loop running, no detection — the resting
              state and the default after boot/crash
    face      face-recognition overlay; the production idle/face/gesture
              state machine (mode_controller.CameraModeController) also
              drives this automatically from GLOBAL_PRESENCE — see below
    gesture   hand-landmark/finger-count overlay
    learn     like face but keeps a clean (undrawn) frame for enrollment

Two things can select a mode:

  1. GLOBAL_PRESENCE ("present"/"absent" on smartmirror/global/presence):
     present -> face for up to FACE_WINDOW_S; a recognized face publishes
     the result and returns to idle (detection off) immediately; no match
     within the window moves to gesture, which then runs with no internal
     timeout until absent returns everything to idle. This is the normal,
     unattended behavior.
  2. A manual mode/set RPC (the dev console's Obličej/Gesta/Čistý buttons).
     This overrides the presence machine for MANUAL_OVERRIDE_S, renewed by
     the caller while the dev screen stays open, so a developer actively
     testing the overlay doesn't have it yanked away — and, deliberately,
     a face match while in manual mode does NOT stop detection the way it
     does in production, so the overlay keeps running to watch.

Previously the camera was handed between two OS processes (this supervisor
and a separate `camera-recognition` daemon, systemctl-stopped/started on
every mode switch) — a second process meant a second chance for the
hardware's exclusive-open to race, and in practice it did: a restart of
either process while the other held the camera left the loser permanently
unable to recognize anyone until manually restarted (it had no retry on
its own single failed open). Folding recognition into this single
long-running process removes that failure mode entirely — there is no
other process to race, hand off to, or restart independently of.

The mode is persisted to `var/camera-mode.state` so a *manual* choice
survives a supervisor restart; presence-driven transitions are not
persisted (a restart mid-conversation should come up idle and wait for the
next presence event, not silently resume detecting).
"""

import logging
import os
import threading
import time

from shared import paths

from . import constants as topics
from .mode_controller import CameraModeController, FACE_WINDOW_S

log = logging.getLogger("camera.supervisor")

STATE_FILE = os.path.join(paths.VAR_DIR, "camera-mode.state")

DEFAULT_WIDTH = 640
DEFAULT_HEIGHT = 480
DEFAULT_TOLERANCE = 0.6
DEFAULT_TARGET_FPS = 15   # cap the stream so the capture loop leaves CPU free
FACE_EVERY = 10           # run face detection every Nth frame (hog is slow)
GESTURE_EVERY = 3         # mediapipe is slow on the Pi
HAND_CONFIDENCE = 0.6
JPEG_QUALITY = 75
CAMERA_OPEN_RETRIES = 10  # survive a transient busy-device open

# Local dev: swap Picamera2 for a plain USB/laptop webcam — set by
# dev/run.sh on a machine with no Pi camera. "picamera2" (the default) is
# what every Pi deploy actually runs; unset or any other value than
# "webcam" keeps that path.
CAMERA_SOURCE = os.environ.get("MIRROR_CAMERA_SOURCE", "picamera2")
WEBCAM_INDEX = int(os.environ.get("MIRROR_WEBCAM_INDEX", "0"))

VALID_RESOLUTIONS = [(640, 480), (1280, 720), (1920, 1080), (2592, 1944)]

# Picamera2 image controls this feature exposes over MQTT, with their
# sensor-independent defaults — same values as shared/db.py's
# DEVICE_DEFAULTS["camera"], duplicated here as plain data so a DB-unreachable
# boot still has something sane to apply (same pattern as _camera_config()
# below). None means "leave it to the sensor's own auto/default behavior".
CAMERA_CONTROL_DEFAULTS = {
    "brightness": 0.0, "contrast": 1.0, "saturation": 1.0, "sharpness": 1.0,
    "auto_exposure": True, "exposure_time_us": None, "exposure_value": 0.0,
    "auto_white_balance": True, "awb_mode": "Auto",
    "analogue_gain": None, "noise_reduction": "Fast",
}
CAMERA_CONTROL_KEYS = tuple(CAMERA_CONTROL_DEFAULTS)

# name -> (libcamera control name(s), how to build the set_controls() value)
# AWB mode / noise reduction are enums resolved lazily (import libcamera.controls
# only when actually used, so this module still imports without it installed).
_AWB_MODE_NAMES = ("Auto", "Incandescent", "Tungsten", "Fluorescent",
                   "Indoor", "Daylight", "Cloudy", "Custom")
_NOISE_REDUCTION_NAMES = ("Off", "Fast", "HighQuality", "Minimal")

# cv2 constants, resolved lazily so this module still imports without opencv.
_CV2_ROTATION_CODES = {90: "ROTATE_90_CLOCKWISE", 180: "ROTATE_180",
                       270: "ROTATE_90_COUNTERCLOCKWISE"}


class _Cv2Rotation(dict):
    """Maps degrees → the cv2 rotation code, 0 → None (no rotation)."""

    def get(self, degrees, default=None):      # noqa: D102
        name = _CV2_ROTATION_CODES.get(int(degrees or 0))
        if name is None:
            return default
        import cv2
        return getattr(cv2, name)


_CV2_ROTATION = _Cv2Rotation()


def _camera_config() -> dict:
    """Camera settings from `camera_config`, falling back to the constants
    above if the DB is unreachable — the supervisor must still start and
    serve a stream on a broken DB."""
    # 180 is right for the Pi, where the camera is physically mounted
    # upside down (see CLAUDE.md "Target hardware") — a laptop/USB webcam
    # used for local dev (webcam_source.py) isn't, so default to no
    # rotation there instead. The DB's own `rotation` row (seeded 180 for
    # the Pi) still wins if one is actually set — this is only the
    # fallback when the DB has nothing to say.
    default_rotation = 0 if CAMERA_SOURCE == "webcam" else 180
    out = {"width": DEFAULT_WIDTH, "height": DEFAULT_HEIGHT,
           "tolerance": DEFAULT_TOLERANCE, "rotation": default_rotation,
           "target_fps": DEFAULT_TARGET_FPS,
           "controls": dict(CAMERA_CONTROL_DEFAULTS)}
    try:
        from data import device_config
        from shared import db
        db.init()
        cfg = device_config.resolve("camera")
        if cfg.get("resolution_width"):
            out["width"] = int(cfg["resolution_width"])
        if cfg.get("resolution_height"):
            out["height"] = int(cfg["resolution_height"])
        if cfg.get("recognition_tolerance") is not None:
            out["tolerance"] = float(cfg["recognition_tolerance"])
        if CAMERA_SOURCE != "webcam" and cfg.get("rotation") is not None:
            out["rotation"] = int(cfg["rotation"])
        if cfg.get("framerate"):
            out["target_fps"] = int(cfg["framerate"])
        for key in CAMERA_CONTROL_KEYS:
            if key in cfg:
                out["controls"][key] = cfg[key]
    except Exception as exc:  # noqa: BLE001
        log.warning("camera_config unreadable, using constants: %s", exc)
    return out

# "learn" is a streaming mode used by face enrollment; it is not offered in
# the dev console's three-button row, only entered by the enrollment flow.
MODES = ("idle", "face", "gesture", "learn")
DEFAULT_MODE = "idle"

_OVERLAY_FOR = {"face": "face", "gesture": "gesture", "learn": "learn"}


class StreamingOutput:
    """Holds the latest JPEG frame; stream handlers wait on the condition."""

    def __init__(self):
        self.frame = None
        self.condition = threading.Condition()

    def write(self, buf: bytes) -> None:
        with self.condition:
            self.frame = buf
            self.condition.notify_all()


class Supervisor:
    def __init__(self, width=None, height=None, tolerance=None,
                 encodings=paths.ENCODINGS_PATH):
        # Camera settings live in `camera_config` (defaults seeded by the
        # migration); an explicit argument still wins, so the CLI flags in
        # service.py keep working. The camera is the one device without
        # per-profile overrides: it is what determines the profile, so it
        # cannot be configured per person.
        cfg = _camera_config()
        self.width = width if width is not None else cfg["width"]
        self.height = height if height is not None else cfg["height"]
        self.tolerance = (tolerance if tolerance is not None
                          else cfg["tolerance"])
        self.rotation = cfg["rotation"]
        self.target_fps = cfg["target_fps"]
        self.controls = cfg["controls"]
        self.encodings = encodings

        self.output = StreamingOutput()
        self.lock = threading.RLock()          # serialize mode transitions
        self.mode = DEFAULT_MODE
        self._controller = CameraModeController()
        self._face_timer = None  # threading.Timer for the 5s face window

        # One persistent camera instance and one capture thread, open for
        # the supervisor's entire life — idle just means no overlay, not no
        # camera. That keeps present->face instant (no camera reopen on the
        # hot path) and keeps the MJPEG stream always live for the dev tab.
        self.picam = None
        self.overlay = None       # "face" | "gesture" | "learn" | None
        self.last_raw = None      # latest clean frame, for enrollment capture
        self.capture_thread = None
        self.stop_capture = threading.Event()
        self.camera_open = False
        self.fps = 0.0

        # lazily-built detectors, cached across overlay switches
        self._mp = None
        self._hands = None
        self._count_fingers = None
        self._fr = None
        self._known_encodings = None
        self._known_names = None
        self._last_faces = []
        self._last_hands = []
        self._jpeg_encoder = None
        self._tjpf_rgb = None

        # Set by the service so mode/state changes reach MQTT.
        self.on_state_change = None
        self._publish = None   # set by service.py — publish(topic, payload)

    # ---- persistence -------------------------------------------------- #
    def load_mode(self) -> str:
        try:
            with open(STATE_FILE) as f:
                m = f.read().strip()
            if m in MODES:
                return m
        except FileNotFoundError:
            pass
        except Exception as exc:  # noqa: BLE001
            log.warning("could not read state file: %s", exc)
        return DEFAULT_MODE

    def save_mode(self, mode: str) -> None:
        try:
            os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
            with open(STATE_FILE, "w") as f:
                f.write(mode)
        except Exception as exc:  # noqa: BLE001
            log.warning("could not write state file: %s", exc)

    # ---- mode transitions --------------------------------------------- #
    def _set_overlay_mode(self, mode: str) -> None:
        """Flip to `mode`'s overlay and make sure the capture loop is
        running. No persistence, no controller interaction — just the
        mechanical part shared by every caller (manual RPC, presence
        machine, the 5s timer)."""
        self.overlay = _OVERLAY_FOR.get(mode)
        self._ensure_capture()
        self.mode = mode
        log.info("mode active: %s", mode)

    def apply_mode(self, mode: str) -> None:
        """A manual dev-tab choice — overrides the presence machine for a
        while (mode_controller.MANUAL_OVERRIDE_S) and persists across a
        restart."""
        if mode not in MODES:
            raise ValueError(f"unknown mode: {mode}")
        with self.lock:
            log.info("switching mode (manual): %s -> %s", self.mode, mode)
            self._cancel_face_timer()
            self._controller.apply_manual(mode, time.monotonic())
            self._set_overlay_mode(mode)
            self.save_mode(mode)
        self._notify()

    def renew_manual_override(self) -> None:
        """Call periodically while the dev console stays open (same idea as
        radar's live-target stream renewal) so the override doesn't expire
        mid-session."""
        with self.lock:
            self._controller.renew_manual(time.monotonic())

    def release_manual_override(self) -> None:
        """The dev console closed. Hands control back to the presence
        machine — if someone was already present while the developer was
        testing, re-enter face detection immediately rather than waiting
        for a fresh presence event that may never come."""
        with self.lock:
            next_mode = self._controller.release_manual(time.monotonic())
            if next_mode is None:
                return
            log.info("manual override released -> %s", next_mode)
            self._cancel_face_timer()
            self._set_overlay_mode(next_mode)
            if next_mode == "face":
                self._start_face_timer()
        self._notify()

    # ---- presence-driven state machine --------------------------------- #
    def on_presence(self, payload: str) -> None:
        """Wired to GLOBAL_PRESENCE by mqtt.py. payload is "present" or
        "absent"."""
        payload = (payload or "").strip()
        with self.lock:
            next_mode = self._controller.on_presence(payload, time.monotonic())
            if next_mode is None:
                return
            log.info("presence=%s -> mode %s", payload, next_mode)
            self._cancel_face_timer()
            self._set_overlay_mode(next_mode)
            if next_mode == "face":
                self._start_face_timer()
        self._notify()

    def _start_face_timer(self) -> None:
        self._face_timer = threading.Timer(FACE_WINDOW_S, self._on_face_timeout)
        self._face_timer.daemon = True
        self._face_timer.start()

    def _cancel_face_timer(self) -> None:
        if self._face_timer is not None:
            self._face_timer.cancel()
            self._face_timer = None

    def _on_face_timeout(self) -> None:
        with self.lock:
            self._face_timer = None
            next_mode = self._controller.on_face_timeout(time.monotonic())
            if next_mode is None:
                return
            log.info("face window elapsed -> %s", next_mode)
            self._set_overlay_mode(next_mode)
        self._notify()

    def _on_face_result(self, name) -> None:
        """Called from the capture loop after each face-detection pass
        (every FACE_EVERY frames). `name` is the matched profile name, or
        None if no known face was in frame this pass."""
        matched = name is not None
        publish_needed = False
        with self.lock:
            next_mode = self._controller.on_face_result(matched, time.monotonic())
            # In manual/dev-tab mode a match doesn't change mode (see
            # mode_controller's docstring) but we still want to publish —
            # the production path publishes exactly when the controller
            # decides to stop (next_mode == "idle"); manual mode publishes
            # on every match so the dev tab's "detected" readout updates.
            if matched and (next_mode == "idle" or not self._controller.presence_driven):
                publish_needed = True
            if next_mode is not None:
                self._cancel_face_timer()
                self._set_overlay_mode(next_mode)
        if publish_needed and self._publish:
            self._publish(topics.RECOGNITION, {"user": name})
        if next_mode is not None:
            self._notify()

    def set_resolution(self, width: int, height: int) -> None:
        if (width, height) not in VALID_RESOLUTIONS:
            raise ValueError(f"invalid resolution: {width}x{height}")
        with self.lock:
            log.info("changing resolution: %dx%d -> %dx%d",
                     self.width, self.height, width, height)
            self.width, self.height = width, height
            if self.camera_open:
                was_capturing = (self.capture_thread is not None
                                 and self.capture_thread.is_alive())
                self._pause_capture()
                self._release_camera()
                if was_capturing:
                    self._ensure_capture()
        self._notify()

    # ---- image/sensor controls ----------------------------------------- #
    def _build_picamera_controls(self, settings: dict) -> dict:
        """Translate our plain settings dict into a Picamera2
        `set_controls()` payload, skipping anything not advertised by this
        sensor (fixed-focus modules, HQ cam without AF, etc. simply don't
        get those keys) and anything left as `None` (auto/sensor default).

        `libcamera` is imported lazily, only when an AWB/noise-reduction
        enum is actually needed, so this stays callable (for the plain
        float/bool/int controls) on a dev machine with no `libcamera`
        installed — same "hardware-free test suite" contract as the rest
        of this feature.
        """
        advertised = self.picam.camera_controls if self.picam else {}
        out = {}

        def want(name):
            return not advertised or name in advertised

        if settings.get("brightness") is not None and want("Brightness"):
            out["Brightness"] = float(settings["brightness"])
        if settings.get("contrast") is not None and want("Contrast"):
            out["Contrast"] = float(settings["contrast"])
        if settings.get("saturation") is not None and want("Saturation"):
            out["Saturation"] = float(settings["saturation"])
        if settings.get("sharpness") is not None and want("Sharpness"):
            out["Sharpness"] = float(settings["sharpness"])

        if want("AeEnable"):
            out["AeEnable"] = bool(settings.get("auto_exposure", True))
        if settings.get("exposure_time_us") is not None and want("ExposureTime"):
            # Setting ExposureTime directly flips libcamera's
            # ExposureTimeMode to manual for us (picamera2 request.py) —
            # auto_exposure only matters when this is None.
            out["ExposureTime"] = int(settings["exposure_time_us"])
        if settings.get("exposure_value") is not None and want("ExposureValue"):
            out["ExposureValue"] = float(settings["exposure_value"])

        if want("AwbEnable"):
            out["AwbEnable"] = bool(settings.get("auto_white_balance", True))
        awb_mode = settings.get("awb_mode")
        if awb_mode and awb_mode in _AWB_MODE_NAMES and want("AwbMode"):
            from libcamera import controls as lc
            out["AwbMode"] = getattr(lc.AwbModeEnum, awb_mode)

        if settings.get("analogue_gain") is not None and want("AnalogueGain"):
            # Hard floor per libcamera: cannot be set below 1.0.
            out["AnalogueGain"] = max(1.0, float(settings["analogue_gain"]))

        nr = settings.get("noise_reduction")
        if nr and nr in _NOISE_REDUCTION_NAMES and "NoiseReductionMode" in advertised:
            from libcamera import controls as lc
            out["NoiseReductionMode"] = getattr(
                lc.draft.NoiseReductionModeEnum, nr)

        return out

    def _apply_controls(self, settings: dict) -> None:
        """Push `settings` onto the live Picamera2 instance. Best-effort —
        a control this sensor doesn't advertise, or a missing libcamera
        import, must not take the stream down."""
        if self.picam is None or not self.camera_open:
            return
        try:
            payload = self._build_picamera_controls(settings)
            if payload:
                self.picam.set_controls(payload)
        except Exception as exc:  # noqa: BLE001
            log.warning("set_controls failed: %s", exc)

    def set_tolerance(self, tolerance: float) -> None:
        """Live — this is the only copy of the match tolerance now that
        there is one process, unlike before when a separate
        camera-recognition daemon held its own copy read once at its own
        startup."""
        with self.lock:
            self.tolerance = float(tolerance)
        self._notify()

    def set_target_fps(self, fps: int) -> None:
        """Cap the capture loop's rate — read fresh on every frame (see
        _capture_loop), so this takes effect on the very next frame with no
        camera reopen needed, unlike resolution."""
        with self.lock:
            self.target_fps = max(1, int(fps))
        self._notify()

    def set_controls(self, settings: dict) -> None:
        """Update camera image controls (brightness/contrast/exposure/white
        balance/gain/noise reduction). Unknown keys are ignored; `None`
        values are left as "no change" rather than reset to default —
        callers send only what they want to change."""
        with self.lock:
            for key in CAMERA_CONTROL_KEYS:
                if key in settings and settings[key] is not None:
                    self.controls[key] = settings[key]
            self._apply_controls(self.controls)
        self._notify()

    def _notify(self) -> None:
        if self.on_state_change:
            try:
                self.on_state_change(self.health())
            except Exception:  # noqa: BLE001
                log.exception("state change hook failed")

    # ---- camera + capture lifecycle ----------------------------------- #
    def _ensure_camera(self) -> None:
        """Open the single persistent camera instance, or resume it.

        MIRROR_CAMERA_SOURCE=webcam swaps in a plain USB/laptop webcam
        (webcam_source.WebcamSource) for local dev on a machine with no Pi
        camera — see dev/run.sh. Everything past this method (capture loop,
        face/gesture overlays, JPEG encode) is unchanged either way; it only
        ever calls capture_array()/start()/stop()/close()/set_controls(),
        which both classes implement.
        """
        if self.picam is not None:
            if not self.camera_open:
                self.picam.start()
                self.camera_open = True
            return
        if CAMERA_SOURCE == "webcam":
            from .webcam_source import WebcamSource
            self.picam = WebcamSource(WEBCAM_INDEX, self.width, self.height)
            self.camera_open = True
            # No libcamera controls to apply to a plain webcam — skip
            # _apply_controls() rather than let it try and warn on every
            # open (_build_picamera_controls() assumes a Picamera2-style
            # sensor; an empty `camera_controls` from WebcamSource makes it
            # think everything is advertised and attempt the AWB-mode enum
            # import, which fails harmlessly but noisily without libcamera).
            log.info("webcam open (index %d, %dx%d)",
                     WEBCAM_INDEX, self.width, self.height)
            return
        from picamera2 import Picamera2
        last_exc = None
        for attempt in range(CAMERA_OPEN_RETRIES):
            picam = None
            try:
                picam = Picamera2()
                picam.configure(picam.create_preview_configuration(
                    main={"size": (self.width, self.height),
                          "format": "RGB888"}))
                picam.start()
                self.picam = picam
                self.camera_open = True
                self._apply_controls(self.controls)
                log.info("camera open (%dx%d)", self.width, self.height)
                return
            except Exception as exc:  # noqa: BLE001 — device may be busy
                last_exc = exc
                if picam is not None:
                    try:
                        picam.close()
                    except Exception:  # noqa: BLE001
                        pass
                log.info("camera busy, retry %d/%d", attempt + 1,
                         CAMERA_OPEN_RETRIES)
                time.sleep(0.5)
        raise RuntimeError(f"could not open camera: {last_exc}")

    def _ensure_capture(self) -> None:
        self._ensure_camera()
        if self.capture_thread is None or not self.capture_thread.is_alive():
            self.stop_capture.clear()
            self.capture_thread = threading.Thread(target=self._capture_loop,
                                                   daemon=True)
            self.capture_thread.start()

    def _pause_capture(self) -> None:
        """Stop the capture thread and pause the camera (keep the instance)."""
        if self.capture_thread and self.capture_thread.is_alive():
            self.stop_capture.set()
            self.capture_thread.join(timeout=5)
        self.capture_thread = None
        if self.picam is not None and self.camera_open:
            try:
                self.picam.stop()
            except Exception:  # noqa: BLE001
                pass
        self.camera_open = False
        self.fps = 0.0

    def _release_camera(self) -> None:
        """Fully close the camera. Only used by set_resolution() (which
        genuinely needs to reconfigure the sensor) and shutdown() — there is
        no other process to hand the device to any more."""
        if self.picam is not None:
            try:
                self.picam.close()
            except Exception:  # noqa: BLE001
                pass
            self.picam = None
        self.camera_open = False

    def shutdown(self) -> None:
        self._cancel_face_timer()
        self._pause_capture()
        self._release_camera()

    def _encode_jpeg(self, cv2, frame) -> bytes:
        """TurboJPEG when available (3-5× faster on the Pi), cv2 otherwise."""
        if self._jpeg_encoder is None:
            try:
                from turbojpeg import TJPF_RGB, TurboJPEG
                self._jpeg_encoder = TurboJPEG()
                self._tjpf_rgb = TJPF_RGB
                log.info("TurboJPEG encoder initialized")
            except ImportError:
                log.warning("TurboJPEG not available, falling back to cv2")
                self._jpeg_encoder = False   # sentinel: do not retry
        if self._jpeg_encoder:
            return self._jpeg_encoder.encode(frame, quality=JPEG_QUALITY,
                                             pixel_format=self._tjpf_rgb)
        # cv2 expects BGR; our frames are RGB.
        ok, jpg = cv2.imencode(".jpg", cv2.cvtColor(frame, cv2.COLOR_RGB2BGR),
                               [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
        return jpg.tobytes() if ok else None

    def _capture_loop(self) -> None:
        import cv2
        frame_idx = 0
        last_t = time.monotonic()
        try:
            for _ in range(3):   # discard warm-up frames
                self.picam.capture_array()
            while not self.stop_capture.is_set():
                frame = self.picam.capture_array()        # RGB888
                # The camera is mounted upside down on this mirror, so the
                # seeded default is 180. Read from camera_config, not pinned
                # in code, because remounting the camera is a config change.
                rot = _CV2_ROTATION.get(self.rotation)
                if rot is not None:
                    frame = cv2.rotate(frame, rot)
                frame_idx += 1

                overlay = self.overlay
                if overlay == "gesture":
                    self._draw_gesture(frame, frame_idx)
                elif overlay == "face":
                    matched = self._draw_face(cv2, frame, frame_idx)
                    if matched is not None:
                        self._on_face_result(matched)
                elif overlay == "learn":
                    # snapshot the clean frame BEFORE drawing, for enrollment
                    self.last_raw = frame.copy()

                now = time.monotonic()
                dt = now - last_t
                last_t = now
                if dt > 0:
                    self.fps = 0.9 * self.fps + 0.1 * (1.0 / dt)

                jpg = self._encode_jpeg(cv2, frame)
                if jpg:
                    self.output.write(jpg)

                frame_time = time.monotonic() - now
                target = 1.0 / self.target_fps
                if frame_time < target:
                    time.sleep(target - frame_time)
        except Exception as exc:  # noqa: BLE001
            log.exception("capture loop error: %s", exc)
        finally:
            self.fps = 0.0
            log.info("capture loop stopped")

    # ---- overlays (lazy, cached across switches) ---------------------- #
    def _draw_gesture(self, frame, frame_idx) -> None:
        if self._hands is False:
            return  # mp.solutions unavailable on this platform — see below
        if self._hands is None:
            import mediapipe as mp
            from .gestures import count_fingers
            # Some mediapipe builds (notably the macOS-arm64 PyPI wheel used
            # for local dev with a webcam — see webcam_source.py) ship
            # without the legacy `mp.solutions` API this overlay is built
            # on; every Pi install (requirements.txt's mediapipe>=0.10.0 on
            # Linux) has it. Degrade to "no gesture overlay" rather than
            # taking the whole capture loop down over a platform gap.
            if not hasattr(mp, "solutions"):
                log.warning("mediapipe has no .solutions API on this "
                           "platform — gesture detection disabled")
                self._hands = False
                return
            self._mp = mp
            self._count_fingers = count_fingers
            self._hands = mp.solutions.hands.Hands(
                static_image_mode=False, max_num_hands=1,
                min_detection_confidence=HAND_CONFIDENCE,
                min_tracking_confidence=HAND_CONFIDENCE)
        mp = self._mp
        new_result = frame_idx % GESTURE_EVERY == 0
        if new_result:
            results = self._hands.process(frame)
            self._last_hands = []
            if results.multi_hand_landmarks:
                for lm, handed in zip(results.multi_hand_landmarks,
                                      results.multi_handedness):
                    self._last_hands.append(
                        (lm, handed, self._count_fingers(lm, handed)))
        # Draw the cached result on every frame, so the overlay stays smooth
        # even though detection only runs every GESTURE_EVERY frames.
        for lm, _handed, _n in self._last_hands:
            mp.solutions.drawing_utils.draw_landmarks(
                frame, lm, mp.solutions.hands.HAND_CONNECTIONS,
                mp.solutions.drawing_styles.get_default_hand_landmarks_style(),
                mp.solutions.drawing_styles.get_default_hand_connections_style())
        # Publish once per detection cycle (not every frame) while a real
        # person is in range — production only; manual/dev-tab gesture mode
        # just draws, same as it always has, so testing doesn't spam MQTT.
        if new_result and self._last_hands and self._controller.presence_driven:
            if self._publish:
                self._publish(topics.GESTURE, {"fingers": self._last_hands[0][2]})

    def _draw_face(self, cv2, frame, frame_idx):
        """Detects + draws every FACE_EVERY frames, draws the cached result
        on every frame in between. Returns the matched profile name on a
        frame where detection just ran and found a known face, else None
        (covers both "no detection ran this frame" and "ran but no match")
        — the caller only acts on a non-None return."""
        if self._fr is None:
            import face_recognition as fr
            self._fr = fr
            self._known_encodings, self._known_names = self._load_encodings()
        fr = self._fr
        matched = None
        if frame_idx % FACE_EVERY == 0:
            locs = fr.face_locations(frame, model="hog",
                                     number_of_times_to_upsample=0)
            faces = []
            for (top, right, bottom, left), enc in zip(
                    locs, fr.face_encodings(frame, locs)):
                name = "unknown"
                if self._known_encodings:
                    matches = fr.compare_faces(self._known_encodings, enc,
                                               tolerance=self.tolerance)
                    for known, hit in zip(self._known_names, matches):
                        if hit:
                            name = known
                            break
                faces.append((top, right, bottom, left, name))
                if name != "unknown" and matched is None:
                    matched = name
            self._last_faces = faces
        for (top, right, bottom, left, _name) in self._last_faces:
            cv2.rectangle(frame, (left, top), (right, bottom), (255, 0, 0), 1)
        return matched

    def _load_encodings(self):
        import pickle
        try:
            with open(self.encodings, "rb") as f:
                data = pickle.load(f)
            log.info("loaded %d face encodings: %s", len(data["encodings"]),
                     ", ".join(sorted(set(data["names"]))) or "none")
            return data["encodings"], data["names"]
        except Exception as exc:  # noqa: BLE001
            log.warning("could not load encodings (%s): %s", self.encodings, exc)
            return [], []

    def drop_encoding_cache(self) -> None:
        """Force a reload on the next face/learn frame (after retraining)."""
        self._fr = None
        self._known_encodings = None
        self._known_names = None

    # ---- status ------------------------------------------------------- #
    def health(self) -> dict:
        detected_face = None
        finger_count = None
        if self.mode in ("face", "learn") and self._last_faces:
            detected_face = self._last_faces[0][4] or "unknown"
        if self.mode == "gesture" and self._last_hands:
            finger_count = self._last_hands[0][2]
        return {
            "mode": self.mode,
            "modes": list(MODES),
            "camera_open": self.camera_open,
            "presence_driven": self._controller.presence_driven,
            "fps": round(self.fps, 1),
            "target_fps": self.target_fps,
            "width": self.width,
            "height": self.height,
            "tolerance": self.tolerance,
            "detected_face": detected_face,
            "finger_count": finger_count,
            "controls": dict(self.controls),
        }
