"""Messages of the `modules` feature. No rules, those are in service.py.

Commands come with the number of a module, its name and address are known by
`data`. Waiting for it and working with the disk takes time, so every command
has its own thread.
"""

from features.modules.constants import WATCH_S
from features.modules.service import Modules, ModulesError
from shared.bus import Bus, BusError


class ModulesMqtt:
    def __init__(self, bus: Bus):
        self.bus = bus
        self.modules = Modules(
            send_installed=lambda names: bus.state({"installed": names}),
            send_progress=lambda name, progress: bus.state(progress, name=f"install/{name}"))
        bus.uses("data", "catalog-get", "module-uninstall")
        self._command("install", self._install)
        self._command("uninstall", self._uninstall)
        self._command("description", self._description)
        self._command("asset-get", lambda p: self.modules.asset(p.get("file")))

    def start(self) -> None:
        self.modules.start()
        self.bus.start()
        self.bus.call_later(WATCH_S, self._watch)

    def _watch(self) -> None:
        try:
            self.modules.watch()
        finally:
            self.bus.call_later(WATCH_S, self._watch)

    def _command(self, name: str, handler) -> None:
        def run(payload: dict):
            try:
                return handler(payload)
            except ModulesError as e:
                raise BusError(e.code) from None
        self.bus.on_command(name, run, own_thread=True)

    def _module(self, payload: dict) -> tuple[str, str]:
        module = self.bus.request("data", "catalog-get", {"moduleId": payload.get("moduleId")})
        return module["moduleName"], module["repoUrl"]

    def _install(self, payload: dict) -> None:
        self.modules.install(*self._module(payload))

    def _uninstall(self, payload: dict) -> None:
        # A refusal goes on unchanged, with who uses the module.
        allowed = self.bus.request("data", "module-uninstall", {
            "moduleId": payload.get("moduleId"), "profileId": payload.get("profileId")})
        self.modules.uninstall(allowed["moduleName"])

    def _description(self, payload: dict) -> dict:
        return self.modules.description(*self._module(payload))
