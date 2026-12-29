"""Working folders of the workshop and moving a finished module to the mirror.

    <workspace>/<sessionId>/draft.json        what is known about the module
    <workspace>/<sessionId>/<moduleName>/     the module, here the agent works

The number of the conversation is enough to find everything, also after a
restart.
"""

import json
import os
import re
import shutil
import unicodedata

from features.ai_modules.constants import (
    FIELDS_FILE, MODULE_NAME, NEW_VERSION, NOT_PUBLISHED, OLD_VERSION)
from shared import paths, systemctl


def normalize_name(name: str) -> str:
    """"Počasí doma" -> "MMM-Pocasi-doma". Empty when nothing is left."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    text = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-")
    if text.upper().startswith("MMM-"):
        text = text[4:]
    return f"MMM-{text}"[:80].rstrip("-") if text and text.upper() != "MMM" else ""


# --------------------------------------------------------------------------- #
# working folders
# --------------------------------------------------------------------------- #
def create(session_id: int, name: str, files: dict[str, str], **known) -> None:
    folder = _start(session_id, name)
    os.makedirs(folder)
    for file, text in files.items():
        with open(os.path.join(folder, file), "w", encoding="utf-8") as f:
            f.write(text)
    _finish(session_id, name, known)


def copy_from_mirror(session_id: int, name: str, fields: list[dict]) -> None:
    """The agent sees also the settings the module has in the catalog."""
    folder = _start(session_id, name)
    shutil.copytree(installed_folder(name), folder, symlinks=True,
                    ignore=shutil.ignore_patterns("node_modules", ".git"))
    with open(os.path.join(folder, FIELDS_FILE), "w", encoding="utf-8") as f:
        json.dump(fields, f, ensure_ascii=False, indent=2)
    _finish(session_id, name, {"fields": fields})


def _start(session_id: int, name: str) -> str:
    delete(session_id)      # from a database that does not exist any more
    os.makedirs(_root(session_id))
    return os.path.join(_root(session_id), name)


def _finish(session_id: int, name: str, known: dict) -> None:
    """Last, so that a folder without it is not complete."""
    with open(_draft_file(session_id), "w", encoding="utf-8") as f:
        json.dump({"name": name, **known}, f, ensure_ascii=False)


def draft(session_id: int) -> dict | None:
    """name and what else was given to create(), None without a folder."""
    try:
        with open(_draft_file(session_id), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def folder_of(session_id: int) -> str | None:
    known = draft(session_id)
    return os.path.join(_root(session_id), known["name"]) if known else None

def delete(session_id: int) -> None:
    if os.path.isdir(_root(session_id)):
        shutil.rmtree(_root(session_id))


def file_path(session_id: int, path: str) -> str | None:
    """A file inside the working folder. None for everything else, also for a
    link that leads out."""
    folder = folder_of(session_id)
    if not folder or not isinstance(path, str) or "\0" in path:
        return None
    folder = os.path.realpath(folder)
    full = os.path.realpath(os.path.join(folder, path))
    return full if full.startswith(folder + os.sep) and os.path.isfile(full) else None


def fields(session_id: int) -> list[dict] | None:
    """Settings the agent wrote. None when there is nothing new to save.
    Raises ValueError when the file is wrong."""
    path = file_path(session_id, FIELDS_FILE)
    if path is None:
        return None
    with open(path, encoding="utf-8") as f:
        found = json.load(f)
    if not isinstance(found, list) or not all(
            isinstance(field, dict) and isinstance(field.get("key"), str) and field["key"]
            for field in found):
        raise ValueError("fields.json is not a list of settings")
    if len({field["key"] for field in found}) != len(found):
        raise ValueError("two settings with the same key")
    return None if found == draft(session_id).get("fields") else found


def _root(session_id: int) -> str:
    return os.path.join(paths.AI_MODULES_WORKSPACE_DIR, str(session_id))


def _draft_file(session_id: int) -> str:
    return os.path.join(_root(session_id), "draft.json")


# --------------------------------------------------------------------------- #
# the mirror
# --------------------------------------------------------------------------- #
def installed_folder(name: str) -> str | None:
    """Not for modules that come with MagicMirror, the mirror would not load a
    changed copy of them."""
    path = _mirror(name)
    return path if MODULE_NAME.fullmatch(name) and os.path.isdir(path) else None


def any_folder(name: str) -> str | None:
    """Also of a module that comes with MagicMirror, only for reading."""
    built_in = os.path.join(paths.MM_DEFAULT_MODULES_DIR, name)
    return installed_folder(name) or (
        built_in if MODULE_NAME.fullmatch(name) and os.path.isdir(built_in) else None)


def publish(session_id: int) -> None:
    """Put the module on the mirror, with its packages. The previous version
    is kept until confirm(). Nothing changes when it fails."""
    name = draft(session_id)["name"]
    new, old = _mirror(NEW_VERSION + name), _mirror(OLD_VERSION + name)
    shutil.rmtree(new, ignore_errors=True)
    try:
        shutil.copytree(folder_of(session_id), new, symlinks=True,
                        ignore=shutil.ignore_patterns(*NOT_PUBLISHED))
        if _has_packages(new):
            code, output = systemctl.npm_install(new)
            if code != 0:
                raise RuntimeError(f"npm: {output[-400:]}")
        shutil.rmtree(old, ignore_errors=True)
        if os.path.isdir(_mirror(name)):
            os.rename(_mirror(name), old)
        os.rename(new, _mirror(name))
    except BaseException:
        shutil.rmtree(new, ignore_errors=True)
        _restore(name)
        raise


def confirm(name: str) -> None:
    shutil.rmtree(_mirror(OLD_VERSION + name), ignore_errors=True)


def take_back(name: str) -> None:
    """The new version could not be written into the catalog."""
    shutil.rmtree(_mirror(name), ignore_errors=True)
    _restore(name)


def clean_up() -> None:
    """After a crash in the middle of publish()."""
    if not os.path.isdir(paths.MM_MODULES_DIR):
        return
    for entry in os.listdir(paths.MM_MODULES_DIR):
        if entry.startswith(NEW_VERSION):
            shutil.rmtree(_mirror(entry), ignore_errors=True)
        elif entry.startswith(OLD_VERSION):
            name = entry.removeprefix(OLD_VERSION)
            _restore(name)
            confirm(name)


def _restore(name: str) -> None:
    old = _mirror(OLD_VERSION + name)
    if os.path.isdir(old) and not os.path.isdir(_mirror(name)):
        os.rename(old, _mirror(name))


def _has_packages(folder: str) -> bool:
    try:
        with open(os.path.join(folder, "package.json"), encoding="utf-8") as f:
            return bool(json.load(f).get("dependencies"))
    except FileNotFoundError:
        return False


def _mirror(folder: str) -> str:
    return os.path.join(paths.MM_MODULES_DIR, folder)
