"""Detailed description of a module: its README from the disk, or from the
internet when it is not installed."""

import os
import urllib.request

from features.modules import disk
from features.modules.constants import (
    MAX_README_SIZE, README_NAMES, README_TIMEOUT_S, REPO_URL)


def read(name: str, url: str) -> tuple[str, str]:
    """(markdown, address that pictures in the text are relative to). Empty
    texts when there is none."""
    folder = disk.folder_of(name)
    if folder:
        return _from_disk(folder), ""
    return _from_internet(url)


def _from_disk(folder: str) -> str:
    for name in README_NAMES:
        path = os.path.join(folder, name)
        if os.path.isfile(path):
            with open(path, "rb") as f:
                return f.read(MAX_README_SIZE).decode("utf-8", "replace")
    return ""


def raw_address(url: str) -> str:
    """Where files of the repository are, in its main branch."""
    if not REPO_URL.fullmatch(url or ""):
        return ""
    url = url.rstrip("/").removesuffix(".git")
    if url.startswith("https://gitlab.com/"):
        return f"{url}/-/raw/HEAD/"
    return url.replace("https://github.com/", "https://raw.githubusercontent.com/") + "/HEAD/"


def _from_internet(url: str) -> tuple[str, str]:
    base = raw_address(url)
    for name in README_NAMES if base else ():
        request = urllib.request.Request(base + name, headers={"User-Agent": "smartmirror"})
        try:
            with urllib.request.urlopen(request, timeout=README_TIMEOUT_S) as response:
                return response.read(MAX_README_SIZE).decode("utf-8", "replace"), base
        except OSError:
            continue    # another name, or no internet
    return "", ""
