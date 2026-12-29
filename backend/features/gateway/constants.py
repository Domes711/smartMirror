"""Fixed values of the gateway: what the app may send and what it sees."""

from shared import topics

# --------------------------------------------------------------------------- #
# messages
# --------------------------------------------------------------------------- #
# Commands the app may send. Everything else is refused. Each step of
# docs/v1/plan.md adds what its panel in the dev app needs.
ALLOWED = {
    "data": (
        "config-get", "config-save", "config-reset",
        "profile-create", "profile-update", "profile-delete",
        "message-add", "message-list", "message-delete",
        "scenes-get", "scenes-save",
        "profile-module-add", "profile-module-update", "profile-module-remove",
        "catalog-list", "catalog-get",
        "ai-session-list", "ai-session-get"),
    "display": ("active",),
    "core": ("active", "preview"),
    "modules": ("install", "uninstall", "description"),
    "ai_modules": ("draft-create", "draft-delete", "edit-open", "message", "install"),
    "radar": ("active", "stream", "calibrate"),
    "distance": ("active", "stream"),
    "mic": ("active", "record"),
    "camera": ("mode", "photo-put", "photo-capture", "photo-delete", "train"),
}

# Commands the gateway sends itself, for its own addresses.
INTERNAL = {
    "camera": ("photo-get",),
    "ai_modules": ("file-get",),
}

# What goes to /api/live. Never scenes/config/set, it contains passwords of
# modules, and never results, they belong only to whoever asked.
LIVE = (
    topics.pattern("+", "online"),
    topics.pattern("+", "state"),
    topics.pattern("data", "state", "+"),
    topics.pattern("camera", "state", "+"),
    topics.pattern("modules", "state", "install/+"),
    *(topics.config(name) for name, feature in topics.FEATURES.items()
      if feature.config and name != "scenes"),
    topics.pattern("data", "event", "+"),
    topics.pattern("camera", "event", "+"),
    topics.pattern("+", "stream"),
    topics.pattern("ai_modules", "stream", "+"),
)

# Longer than the features wait for each other, so that the app learns the
# real reason and not only `timeout`.
RESULT_TIMEOUT_S = 15
# More than that for a recording, on top of its length.
RECORDING_TIMEOUT_S = 10
# Packages of a module from the AI workshop are downloaded meanwhile.
AI_INSTALL_TIMEOUT_S = 5 * 60

# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000

STATUS_OF_ERROR = {
    "invalidInput": 400,
    "notFound": 404,
    "nameTaken": 409,
    "defaultProfile": 409,
    "moduleInUse": 409,
    "moduleNotInstalled": 409,
    "notShown": 409,
    "failed": 500,
    "offline": 503,
    "cameraOffline": 503,
    "timeout": 504,
}

MAX_BODY_SIZE = 1024 * 1024
# 15 MB, as text it is a third longer.
MAX_PHOTO_BODY_SIZE = 21 * 1024 * 1024
MAX_SKIPPED_SIZE = 64 * 1024 * 1024
DEFAULT_CAMERA_PORT = 8001      # the live picture, on this computer
# A connection that does not move for this long is closed.
SOCKET_TIMEOUT_S = 30
# Sent when nothing happens, so that a closed app is noticed.
KEEP_ALIVE_S = 15
# Messages waiting for one slow app. When there are more, it is disconnected
# and starts again from a new snapshot.
MAX_WAITING_MESSAGES = 1000
