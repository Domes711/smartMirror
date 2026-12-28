"""Recognizing faces with the `face_recognition` library.

The face data is a file with numbers of learned faces and the profile each one
belongs to. It is made by training from the photos.
"""

import logging
import os
import pickle
from typing import NamedTuple

log = logging.getLogger(__name__)


class Face(NamedTuple):
    box: tuple                  # top, right, bottom, left
    profile_id: int | None      # None is a face nobody has learned


class FaceRecognizer:
    def __init__(self, path: str):
        self._path = path
        self._library = None
        self._encodings = []
        self._profile_ids = []
        self._loaded = None         # time of the file that is in memory

    def prepare(self) -> None:
        """Loading the library takes seconds. Done before somebody comes, the
        search for a face has only a few."""
        import face_recognition     # not on every computer
        self._library = face_recognition

    def find(self, frame, tolerance: float) -> list[Face]:
        """All faces in the picture (RGB)."""
        if self._library is None:
            self.prepare()
        self._load_new_data()
        boxes = self._library.face_locations(
            frame, model="hog", number_of_times_to_upsample=0)
        return [Face(box, self._whose(encoding, tolerance)) for box, encoding in
                zip(boxes, self._library.face_encodings(frame, boxes))]

    def _whose(self, encoding, tolerance: float) -> int | None:
        """The most similar face, not the first one similar enough."""
        if not self._encodings:
            return None
        distances = list(self._library.face_distance(self._encodings, encoding))
        closest = min(range(len(distances)), key=distances.__getitem__)
        return self._profile_ids[closest] if distances[closest] <= tolerance else None

    def _load_new_data(self) -> None:
        """Again whenever training has written a new file."""
        try:
            changed = os.stat(self._path).st_mtime_ns
        except OSError:
            changed = None
        if changed == self._loaded:
            return
        self._loaded = changed
        self._encodings, self._profile_ids = load_faces(self._path)
        log.info("knows %d faces of %d profiles", len(self._encodings),
                 len(set(self._profile_ids)))


def save_faces(path: str, encodings: list, profile_ids: list[int]) -> None:
    """Whole or not at all, the camera can be reading it right now."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = f"{path}.new"
    with open(temporary, "wb") as f:
        pickle.dump({"encodings": encodings, "profileIds": profile_ids}, f)
    os.replace(temporary, path)


def load_faces(path: str) -> tuple[list, list[int]]:
    """Learned faces and the profile of each. Nothing when there is no usable
    file, for example one from the old version, which has names in it."""
    try:
        with open(path, "rb") as f:
            data = pickle.load(f)
        encodings, profile_ids = list(data["encodings"]), list(data["profileIds"])
    except FileNotFoundError:
        return [], []
    except Exception as e:  # noqa: BLE001
        log.warning("the face data cannot be used (%s), train again", type(e).__name__)
        return [], []
    return encodings, profile_ids
