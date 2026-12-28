#!/usr/bin/env python3
"""One-time move of photos from the old version, run by hand.

The old folders have names of people, the new ones numbers of profiles. Create
the profiles in the new version first, the dev app shows their numbers.

    cd backend
    python3 -m features.camera.tools.convert_photos var/dataset var/dataset domesek=2

Copies `var/dataset/domesek/*` to `var/dataset/2/`. The old folders are never
changed. Train the profiles afterwards.
"""

import argparse
import os
import sys

from features.camera.photos import Photos, jpeg_from_upload

PICTURES = (".jpg", ".jpeg", ".png")


def convert(source: str, target: str, numbers: dict[str, int]) -> dict[str, int]:
    """Returns how many photos of each person were copied. Raises ValueError
    before anything is written."""
    folders = sorted(name for name in os.listdir(source)
                     if os.path.isdir(os.path.join(source, name)) and not name.isdigit())
    missing = [name for name in folders if name not in numbers]
    if missing:
        raise ValueError(f"no profile for: {', '.join(missing)}")
    unknown = [name for name in numbers if name not in folders]
    if unknown:
        raise ValueError(f"no folder: {', '.join(unknown)}")
    photos = Photos(target)
    already = {p["profileId"] for p in photos.all()}
    taken = [name for name in folders if numbers[name] in already]
    if taken:
        raise ValueError(f"profile already has photos: {', '.join(taken)}")

    copied = dict.fromkeys(folders, 0)
    for name in folders:
        for file in sorted(os.listdir(os.path.join(source, name))):
            path = os.path.join(source, name, file)
            if not file.lower().endswith(PICTURES):
                continue
            with open(path, "rb") as f:
                jpeg = jpeg_from_upload(f.read())
            if jpeg is None:
                print(f"skipped, not a picture: photo {copied[name] + 1} of profile "
                      f"{numbers[name]}", file=sys.stderr)
                continue
            photo_id = photos.add(numbers[name], jpeg)
            # The time of the file is the time of the photo.
            os.utime(os.path.join(photos.folder_of(numbers[name]), f"{photo_id}.jpg"),
                     (os.stat(path).st_atime, os.stat(path).st_mtime))
            copied[name] += 1
    return copied


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("source", help="the old dataset")
    parser.add_argument("target", help="the new dataset, can be the same folder")
    parser.add_argument("people", nargs="+", metavar="folder=profileId")
    args = parser.parse_args(argv)
    try:
        numbers = {name: int(number) for name, number in
                   (person.rsplit("=", 1) for person in args.people)}
        copied = convert(args.source, args.target, numbers)
    except (ValueError, OSError) as e:
        print(f"nothing was copied: {e}", file=sys.stderr)
        return 1
    for name, count in copied.items():
        print(f"profile {numbers[name]}: {count} photos")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
