"""Folders with modules: what is there, installing and deleting.

A module gets its real name only when it is complete, and loses it before it
is deleted. So the mirror never sees half of one, not even after a crash.
"""

import os
import shutil

from features.modules.constants import (
    INSTALLING, MODULE_NAME, NOT_MODULES, REMOVING)
from shared import paths, systemctl


class InstallFailed(Exception):
    """git or npm refused. The text is for the log."""


def installed() -> list[str]:
    """Everything the mirror can load, also what comes with it."""
    names = set()
    for folder in (paths.MM_MODULES_DIR, paths.MM_DEFAULT_MODULES_DIR):
        if os.path.isdir(folder):
            names |= {e.name for e in os.scandir(folder) if e.is_dir()
                      and MODULE_NAME.fullmatch(e.name) and e.name not in NOT_MODULES}
    return sorted(names)


def folder_of(name: str) -> str | None:
    for folder in (paths.MM_MODULES_DIR, paths.MM_DEFAULT_MODULES_DIR):
        path = os.path.join(folder, name)
        if os.path.isdir(path):
            return path
    return None


def install(name: str, url: str, on_npm) -> None:
    """Download the module and its packages. `on_npm()` is called between.
    Cleans up when it fails."""
    temporary = _path(INSTALLING + name)
    shutil.rmtree(temporary, ignore_errors=True)
    try:
        code, output = systemctl.git_clone(url, temporary)
        if code != 0:
            raise InstallFailed(f"git: {output[-400:]}")
        if os.path.isfile(os.path.join(temporary, "package.json")):
            on_npm()
            code, output = systemctl.npm_install(temporary)
            if code != 0:
                raise InstallFailed(f"npm: {output[-400:]}")
        os.rename(temporary, _path(name))
    finally:
        shutil.rmtree(temporary, ignore_errors=True)


def remove(name: str) -> None:
    """Only what was added, never a module that comes with the mirror."""
    if not os.path.isdir(_path(name)):
        return
    hidden = _path(REMOVING + name)
    shutil.rmtree(hidden, ignore_errors=True)
    os.rename(_path(name), hidden)
    shutil.rmtree(hidden)


def clean_up() -> list[str]:
    """After a crash. Returns modules whose installation did not finish."""
    unfinished = []
    if os.path.isdir(paths.MM_MODULES_DIR):
        for entry in list(os.scandir(paths.MM_MODULES_DIR)):
            if entry.name.startswith((INSTALLING, REMOVING)):
                shutil.rmtree(entry.path, ignore_errors=True)
            if entry.name.startswith(INSTALLING):
                unfinished.append(entry.name.removeprefix(INSTALLING))
    return unfinished


def _path(folder: str) -> str:
    return os.path.join(paths.MM_MODULES_DIR, folder)
