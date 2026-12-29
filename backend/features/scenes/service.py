"""Rules of the `scenes` feature: prepare the files for the mirror and make
sure it has every module that is in them.

Called by mqtt.py, calls codegen.py. Knows nothing about MQTT.
"""

import logging

from features.scenes import codegen

log = logging.getLogger(__name__)


class Scenes:
    def __init__(self, load_module, restart_mirror, send_state):
        """load_module(module) -> bool: adds one to the running mirror.
        restart_mirror() -> bool: whether it was really restarted."""
        self._load_module = load_module
        self._restart_mirror = restart_mirror
        self._send_state = send_state

    def prepare(self, settings: dict) -> None:
        """The state goes last, the mirror reads the files when it comes."""
        modules = codegen.modules(settings["profileModules"])
        known = codegen.known_modules()
        codegen.write(codegen.pages(settings["scenes"]), modules)
        new = [m for m in modules if (m["id"], m["module"]) not in known]
        restarted = not self._load(new) and self._restart()
        log.info("layout with %d modules is ready, %d new", len(modules), len(new))
        self._send_state({"layoutVersion": settings["layoutVersion"],
                          "restarted": restarted})

    def _load(self, modules: list[dict]) -> bool:
        """Stops at the first one that fails, the restart loads the rest."""
        return all(self._load_module(m) for m in modules)

    def _restart(self) -> bool:
        log.warning("restarting the mirror")
        restarted = self._restart_mirror()
        if not restarted:
            log.error("the mirror could not be restarted, new modules are missing")
        return restarted
