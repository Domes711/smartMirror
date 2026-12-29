"""Rules of the gateway: what it remembers, who gets it and what is allowed.

Knows nothing about MQTT or HTTP.
"""

import queue
import threading

from features.gateway.constants import (
    AI_INSTALL_TIMEOUT_S, ALLOWED, MAX_BODY_SIZE, MAX_PHOTO_BODY_SIZE, MAX_WAITING_MESSAGES,
    RECORDING_TIMEOUT_S, RESULT_TIMEOUT_S,
)
from shared import topics
from shared.hardware import is_fake


class Live:
    """The last value of everything, and the apps that watch it.

    Each app gets a snapshot first and then every message after it. Nothing is
    missing and nothing comes twice, both happen under one lock.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._values = {}       # topic -> payload
        self._apps = set()      # queues of ("snapshot" | "message" | None, data)

    def take(self, topic: str, payload: dict) -> None:
        with self._lock:
            if topics.kind(topic) in topics.RETAINED:
                self._values[topic] = payload
            self._send("message", {"topic": topic, "payload": payload})

    def forget(self) -> None:
        """The broker disappeared. The apps must not show old values as true."""
        with self._lock:
            self._values.clear()
            self._send("snapshot", {})

    def is_online(self, feature: str) -> bool:
        with self._lock:
            return self._values.get(topics.online(feature), {}).get("online") is True

    def open(self) -> queue.Queue:
        """A new app. Read from the queue until None."""
        app = queue.Queue(MAX_WAITING_MESSAGES)
        with self._lock:
            app.put(("snapshot", dict(self._values)))
            self._apps.add(app)
        return app

    def close(self, app: queue.Queue) -> None:
        with self._lock:
            self._apps.discard(app)

    def close_all(self) -> None:
        with self._lock:
            for app in list(self._apps):
                self._disconnect(app)

    def _send(self, kind: str, data: dict) -> None:
        for app in list(self._apps):
            try:
                app.put_nowait((kind, data))
            except queue.Full:
                self._disconnect(app)

    def _disconnect(self, app: queue.Queue) -> None:
        self._apps.discard(app)
        while True:      # make room for the end, the rest is useless
            try:
                app.put_nowait((None, None))
                return
            except queue.Full:
                try:
                    app.get_nowait()
                except queue.Empty:
                    pass


def timeout_of(feature: str, command: str, payload: dict) -> float:
    """How long to wait for the result."""
    match feature, command:
        case "mic", "record" if isinstance(payload.get("seconds"), (int, float)):
            # A nonsense length is refused by mic at once.
            return max(RESULT_TIMEOUT_S, min(payload["seconds"], 60) + RECORDING_TIMEOUT_S)
        case "ai_modules", "install":
            return AI_INSTALL_TIMEOUT_S
        case _:
            return RESULT_TIMEOUT_S


def max_body_of(feature: str, command: str) -> int:
    return MAX_PHOTO_BODY_SIZE if (feature, command) == ("camera", "photo-put") else MAX_BODY_SIZE


def is_dev_mode() -> bool:
    """The live picture shows people at home. Until step 20 adds a password it
    is available only during development."""
    return is_fake()


def is_allowed(feature: str, command: str) -> bool:
    if is_fake() and command in topics.FAKE_COMMANDS.get(feature, ()):
        return True
    return command in ALLOWED.get(feature, ())
