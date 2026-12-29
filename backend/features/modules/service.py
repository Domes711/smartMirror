"""Rules of the `modules` feature: installing, uninstalling, descriptions and
pictures. What a module is called and whether it may go is known by `data`.

Called by mqtt.py, calls disk.py and readme.py. Knows nothing about MQTT.
"""

import base64
import logging
import os
import threading

from features.modules import disk, readme
from features.modules.constants import ASSET_NAME, ASSET_TYPES, MODULE_NAME, REPO_URL
from shared import paths

log = logging.getLogger(__name__)


class ModulesError(Exception):
    """Refused. `code` is one of the codes in docs/v1/."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class Modules:
    def __init__(self, send_installed, send_progress):
        """send_installed(names), send_progress(name, progress)"""
        self._send_installed = send_installed
        self._send_progress = send_progress
        self._installing = set()
        self._reported = None       # the last list that was sent
        self._noticed = None        # a different one, seen once
        # Installing takes minutes and runs beside other commands.
        self._lock = threading.Lock()

    def start(self) -> None:
        for name in disk.clean_up():
            log.warning("%s: the installation did not finish", name)
            self._send_progress(name, {"status": "error", "error": "failed"})
        self.report()

    def report(self) -> None:
        # Two at once must not send an older list after a newer one.
        with self._lock:
            self._reported = disk.installed()
            self._send_installed(self._reported)

    def watch(self) -> None:
        """Called again and again. Reports a change when it lasts: a folder
        that is just being replaced is missing for a moment."""
        with self._lock:
            now = disk.installed()
            if now != self._reported and now == self._noticed:
                self._reported = now
                self._send_installed(now)
            self._noticed = now

    def install(self, name: str, url: str) -> None:
        with self._lock:
            if name in self._installing:
                log.info("%s is already being installed", name)
                return
            self._installing.add(name)
        try:
            # First of all, so that every end has its beginning.
            self._send_progress(name, {"status": "running", "phase": "clone", "percent": 10})
            error = self._try_to_install(name, url)
            self._send_progress(name, {"status": "error", "error": error} if error
                                else {"status": "done", "percent": 100})
        finally:
            with self._lock:
                self._installing.discard(name)
        if not error:
            self.report()

    def _try_to_install(self, name: str, url: str) -> str | None:
        """The code of an error, None when it is installed."""
        if not MODULE_NAME.fullmatch(name) or not REPO_URL.fullmatch(url or ""):
            log.warning("%s cannot be installed from %s", name, url or "nowhere")
            return "invalidInput"
        if disk.folder_of(name):
            return "nameTaken"
        try:
            disk.install(name, url, on_npm=lambda: self._send_progress(
                name, {"status": "running", "phase": "npm", "percent": 50}))
        except Exception as e:  # noqa: BLE001
            log.error("%s was not installed: %s", name, e)
            return "failed"
        log.info("%s was installed", name)
        return None

    def uninstall(self, name: str) -> None:
        """Only after `data` agreed."""
        if not MODULE_NAME.fullmatch(name):
            raise ModulesError("invalidInput")
        disk.remove(name)
        log.info("%s was uninstalled", name)
        self.report()

    @staticmethod
    def description(name: str, url: str) -> dict:
        if not MODULE_NAME.fullmatch(name):
            raise ModulesError("invalidInput")
        markdown, base_url = readme.read(name, url)
        return {"markdown": markdown, "baseUrl": base_url}

    @staticmethod
    def asset(file) -> dict:
        match = ASSET_NAME.fullmatch(file) if isinstance(file, str) else None
        if not match:
            raise ModulesError("invalidInput")
        try:
            with open(os.path.join(paths.MODULE_ASSETS_DIR, file), "rb") as f:
                data = f.read()
        except OSError:
            raise ModulesError("notFound") from None
        return {"type": ASSET_TYPES[match.group(1)],
                "data": base64.b64encode(data).decode()}
