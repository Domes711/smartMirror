"""Rules of the photos: adding, deleting and learning faces from them.

Called by mqtt.py. Knows nothing about MQTT. Functions must be called from one
thread, except for those that say otherwise.
"""

import logging

from features.camera import training
from features.camera.photos import Photos

log = logging.getLogger(__name__)


class Album:
    def __init__(self, photos: Photos, faces_path: str, send_state, run_aside, call_soon):
        """run_aside and call_soon are those of Bus."""
        self._photos = photos
        self._faces_path = faces_path
        self._send_state = send_state
        self._run_aside = run_aside
        self._call_soon = call_soon
        self._waiting = []          # profiles to be learned, the first one now
        self.read = photos.read

    def report(self) -> None:
        self._send_state({"photos": self._photos.all()}, name="photos")

    def add(self, profile_id: int, jpeg: bytes) -> str:
        return self._photos.add(profile_id, jpeg)

    def delete(self, photo_id: str) -> bool:
        return self._photos.delete(photo_id)

    def delete_all(self, profile_id: int) -> None:
        """The photos and what was learned from them."""
        self._photos.delete_all(profile_id)
        training.replace_faces(self._faces_path, profile_id, [])

    # ----------------------------------------------------------------------- #
    # learning
    # ----------------------------------------------------------------------- #
    def train(self, profile_id: int) -> None:
        """Returns at once, the end is in the state. One after another."""
        if profile_id in self._waiting[1:]:
            return
        self._waiting.append(profile_id)
        if len(self._waiting) == 1:
            self._start_next()

    def _start_next(self) -> None:
        profile_id = self._waiting[0]
        self._send_state({"status": "running"}, name="training")

        def learn_face():
            try:
                encodings, error = training.learn(self._photos.folder_of(profile_id)), None
            except (OSError, ValueError) as e:
                log.error("training failed: %s", e)
                encodings, error = [], "failed"
            self._call_soon(self._learned, profile_id, encodings, error)
        if any(p["profileId"] == profile_id for p in self._photos.all()):
            self._run_aside(learn_face)
        else:
            self._call_soon(self._learned, profile_id, [], None)

    def _learned(self, profile_id: int, encodings: list, error: str | None) -> None:
        # The profile could have been deleted meanwhile, then its face must
        # not come back.
        has_photos = any(p["profileId"] == profile_id for p in self._photos.all())
        if error is None and has_photos and encodings:
            training.replace_faces(self._faces_path, profile_id, encodings)
            log.info("learned profile %d from %d photos", profile_id, len(encodings))
            self._send_state({"status": "done"}, name="training")
        else:
            self._send_state({"status": "error", "error": error or "noFace"}, name="training")
        self._waiting.pop(0)
        if self._waiting:
            self._start_next()
