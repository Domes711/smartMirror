"""Messages of the `scenes` feature. No rules, those are in service.py.

The settings contain passwords of modules, never log them.
"""

import logging

from features.scenes.constants import MODULE_LOAD_TIMEOUT_S
from features.scenes.service import Scenes
from shared.bus import Bus, BusError

log = logging.getLogger(__name__)


class ScenesMqtt:
    def __init__(self, bus: Bus, restart_mirror):
        self.bus = bus
        self.scenes = Scenes(self._load_module, restart_mirror, bus.state)
        bus.uses("core", "module-load")
        # Waits for the mirror, so layouts are prepared one after another.
        bus.on_config(self.scenes.prepare)

    def start(self) -> None:
        self.bus.start()

    def _load_module(self, module: dict) -> bool:
        try:
            self.bus.request("core", "module-load", {
                "profileModuleId": int(module["id"]),
                "moduleName": module["module"],
                "moduleConfig": module["config"],
            }, timeout=MODULE_LOAD_TIMEOUT_S)
            return True
        except BusError as e:
            log.warning("module %s was not loaded: %s", module["module"], e.code)
            return False
