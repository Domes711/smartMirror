"""Fixed values of the `camera` feature. No logic. Topics are in
shared/topics.py."""

# --------------------------------------------------------------------------- #
# modes
# --------------------------------------------------------------------------- #
IDLE = "idle"           # nobody is searched for
FACE = "face"           # looks for a known face
GESTURE = "gesture"     # counts fingers
LEARN = "learn"         # dev mode, says whom it sees until it is switched off
DEV_MODES = (LEARN, GESTURE)

FACE_WINDOW_S = 5       # how long it looks for a face
DEV_TIMEOUT_S = 20      # dev mode without a renewal

# Two fingers start a new search.
SEARCH_AGAIN_FINGERS = 2

# --------------------------------------------------------------------------- #
# reading the camera
# --------------------------------------------------------------------------- #
FACE_EVERY = 10         # frames, looking for a face is slow
GESTURE_EVERY = 3
# The same number of fingers this many times in a row. A hand that is going up
# to three fingers must not count as two on the way.
STEADY_FINGERS = 3
WARM_UP_FRAMES = 5
REOPEN_WAIT_S = 5       # after the camera failed
RESOLUTIONS = ((640, 480), (1280, 720), (1920, 1080), (2592, 1944))
JPEG_QUALITY = 75
HAND_CONFIDENCE = 0.6

# --------------------------------------------------------------------------- #
# photos
# --------------------------------------------------------------------------- #
MAX_PHOTO_SIDE = 1280       # enough for a face, and training is faster
PHOTO_QUALITY = 90
PHOTO_TIMEOUT_S = 8         # to open a closed camera and take one
TRAINING_TIMEOUT_S = 600

# --------------------------------------------------------------------------- #
# live picture
# --------------------------------------------------------------------------- #
HOST = "127.0.0.1"
DEFAULT_PORT = 8001

# --------------------------------------------------------------------------- #
# settings until the first ones arrive, the same as in features/data/defaults.py
# --------------------------------------------------------------------------- #
DEFAULTS = {
    "rotation": 180,
    "resolutionWidth": 640,
    "resolutionHeight": 480,
    "framerate": 15,
    "recognitionTolerance": 0.5,
    "brightness": 0.0,
    "contrast": 1.0,
    "saturation": 1.0,
    "sharpness": 1.0,
    "autoExposure": True,
    "exposureTimeUs": None,
    "exposureValue": 0.0,
    "autoWhiteBalance": True,
    "awbMode": "Auto",
    "analogueGain": None,
    "noiseReduction": "Fast",
}
