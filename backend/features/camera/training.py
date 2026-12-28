"""Learning a face from the photos of a profile.

It takes seconds for every photo and would stop everything else the camera
does, so it runs as a separate process:

    python3 -m features.camera.training <folder with photos> <file for the result>
"""

import logging
import os
import pickle
import subprocess
import sys
import tempfile

from features.camera.constants import TRAINING_TIMEOUT_S
from features.camera.recognition import load_faces, save_faces

log = logging.getLogger(__name__)


def learn(photos_folder: str) -> list:
    """Numbers of the faces in the photos, one for each photo with a face.
    Takes long. Raises OSError when it fails."""
    with tempfile.TemporaryDirectory() as folder:
        output = os.path.join(folder, "encodings")
        try:
            result = subprocess.run(
                [sys.executable, "-W", "ignore", "-m", "features.camera.training",
                 photos_folder, output],
                capture_output=True, text=True, timeout=TRAINING_TIMEOUT_S,
                stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            raise OSError("training took too long") from None
        if result.returncode != 0:
            raise OSError(result.stderr.strip()[-300:])
        with open(output, "rb") as f:
            return pickle.load(f)


def replace_faces(path: str, profile_id: int, encodings: list) -> None:
    """New faces of one profile, an empty list forgets it. The others stay."""
    known, profile_ids = load_faces(path)
    kept = [(e, p) for e, p in zip(known, profile_ids) if p != profile_id]
    save_faces(path, [e for e, _ in kept] + encodings,
               [p for _, p in kept] + [profile_id] * len(encodings))


def main(photos_folder: str, output: str) -> None:
    import cv2
    import face_recognition
    encodings = []
    for name in sorted(os.listdir(photos_folder)):
        image = cv2.imread(os.path.join(photos_folder, name))
        if image is None:
            continue
        image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        boxes = face_recognition.face_locations(image)
        if not boxes:
            continue
        # The largest one is the person, the others are only in the background.
        largest = max(boxes, key=lambda b: (b[2] - b[0]) * (b[1] - b[3]))
        encodings += face_recognition.face_encodings(image, [largest])
    with open(output, "wb") as f:
        pickle.dump(encodings, f)


if __name__ == "__main__":
    main(*sys.argv[1:])
