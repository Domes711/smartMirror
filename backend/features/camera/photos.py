"""Photos of people on the disk: `dataset/{profileId}/{photoId}.jpg`.

There is nothing else, no table and no names. The photoId is random and the
time of the file says when the photo was taken. Folders that are not a number
are from the old version and are left alone.
"""

import os
import re
import secrets
import shutil
from datetime import datetime, timezone

from features.camera.constants import MAX_PHOTO_SIDE, PHOTO_QUALITY

PHOTO_ID = re.compile(r"[a-z0-9]{1,32}")


class Photos:
    def __init__(self, folder: str):
        self._folder = folder

    def folder_of(self, profile_id: int) -> str:
        return os.path.join(self._folder, str(profile_id))

    def all(self) -> list[dict]:
        """The oldest first."""
        found = []
        for profile_id in self._profiles():
            for name in os.listdir(self.folder_of(profile_id)):
                photo_id, extension = os.path.splitext(name)
                if extension == ".jpg" and PHOTO_ID.fullmatch(photo_id):
                    taken = os.stat(os.path.join(self.folder_of(profile_id), name)).st_mtime
                    found.append((taken, photo_id, profile_id))
        return [{"photoId": photo_id, "profileId": profile_id,
                 "createdAt": datetime.fromtimestamp(taken, timezone.utc).strftime(
                     "%Y-%m-%dT%H:%M:%SZ")}
                for taken, photo_id, profile_id in sorted(found)]

    def add(self, profile_id: int, jpeg: bytes) -> str:
        photo_id = secrets.token_hex(6)
        os.makedirs(self.folder_of(profile_id), exist_ok=True)
        with open(os.path.join(self.folder_of(profile_id), f"{photo_id}.jpg"), "xb") as f:
            f.write(jpeg)
        return photo_id

    def read(self, photo_id: str) -> bytes | None:
        path = self._find(photo_id)
        if path is None:
            return None
        with open(path, "rb") as f:
            return f.read()

    def delete(self, photo_id: str) -> bool:
        """False when there is no such photo."""
        path = self._find(photo_id)
        if path is None:
            return False
        os.remove(path)
        return True

    def delete_all(self, profile_id: int) -> None:
        if os.path.isdir(self.folder_of(profile_id)):
            shutil.rmtree(self.folder_of(profile_id))

    def _profiles(self) -> list[int]:
        if not os.path.isdir(self._folder):
            return []
        return [int(name) for name in os.listdir(self._folder)
                if name.isascii() and name.isdigit()
                and os.path.isdir(os.path.join(self._folder, name))]

    def _find(self, photo_id) -> str | None:
        """The number comes from the app and becomes a part of a path."""
        if not isinstance(photo_id, str) or not PHOTO_ID.fullmatch(photo_id):
            return None
        for profile_id in self._profiles():
            path = os.path.join(self.folder_of(profile_id), f"{photo_id}.jpg")
            if os.path.isfile(path):
                return path
        return None


# --------------------------------------------------------------------------- #
# pictures
# --------------------------------------------------------------------------- #
def jpeg_from_upload(data: bytes) -> bytes | None:
    """A photo from a phone, the right way up and not too large. Saved again,
    so the place where it was taken does not stay in it. None when it is not a
    picture."""
    import cv2
    import numpy
    image = cv2.imdecode(numpy.frombuffer(data, numpy.uint8), cv2.IMREAD_COLOR)
    return None if image is None else _encode(image)


def jpeg_from_frame(frame) -> bytes:
    """A frame of the camera (RGB)."""
    import cv2
    return _encode(cv2.cvtColor(frame, cv2.COLOR_RGB2BGR))


def _encode(image) -> bytes:
    import cv2
    longer = max(image.shape[:2])
    if longer > MAX_PHOTO_SIDE:
        scale = MAX_PHOTO_SIDE / longer
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, PHOTO_QUALITY])[1].tobytes()
