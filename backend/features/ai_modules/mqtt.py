"""Messages of the `ai_modules` feature. No rules, those are in service.py and
setup_chat.py.

The agent works for minutes, so every command has its own thread.
"""

import logging

from features.ai_modules import workspace
from features.ai_modules.agent import Agent, find_claude
from features.ai_modules.constants import MODEL
from features.ai_modules.service import Workshop, WorkshopError
from features.ai_modules.setup_chat import SetupChats
from shared.bus import Bus, BusError

log = logging.getLogger(__name__)

# The mirror stops the old version and starts the new one.
RELOAD_TIMEOUT_S = 30


class AiModulesMqtt:
    def __init__(self, bus: Bus, agent: Agent):
        self.bus = bus
        self.agent = agent
        self.workshop = Workshop(
            agent, bus.request, lambda number, event: bus.stream(event, name=str(number)))
        self.chats = SetupChats(
            agent, bus.request, lambda chat, event: bus.stream(event, name=f"setup/{chat}"))
        self._installed = {}    # sessionId -> moduleName, until it is reloaded
        bus.uses("data", "catalog-get", "catalog-save", "ai-session-create",
                 "ai-session-get", "ai-session-update", "ai-session-delete",
                 "ai-message-add")
        bus.uses("core", "module-reload")

        workshop, chats = self.workshop, self.chats
        self._command("draft-create", lambda p: workshop.create(
            p.get("name"), p.get("description", "")))
        self._command("edit-open", lambda p: workshop.edit(p.get("moduleId")))
        self._command("draft-delete", lambda p: workshop.delete(p.get("sessionId")))
        self._command("file-get", lambda p: workshop.file(p.get("sessionId"), p.get("path")))
        self._command("message", lambda p: workshop.message(p.get("sessionId"), p.get("message")))
        self._command("install", self._install, after=self._reload)
        self._command("setup-start", lambda p: chats.start(p.get("chatId"), p.get("moduleId")))
        self._command("setup-message", lambda p: chats.message(p.get("chatId"), p.get("message")))
        self._command("setup-end", lambda p: chats.end(p.get("chatId")))

    def start(self) -> None:
        workspace.clean_up()
        claude = find_claude()
        if not claude:
            log.warning("the claude CLI is not installed, the workshop will not answer")
        self.bus.state({"claudeCli": bool(claude), "model": MODEL})
        self.bus.start()

    def stop(self) -> None:
        self.agent.stop_all()
        self.bus.stop()

    def _command(self, name: str, handler, after=None) -> None:
        def run(payload: dict):
            try:
                return handler(payload)
            except WorkshopError as e:
                raise BusError(e.code) from None
        self.bus.on_command(name, run, own_thread=True, after=after)

    def _install(self, payload: dict) -> dict:
        module_id, name = self.workshop.install(payload.get("sessionId"))
        self._installed[payload["sessionId"]] = name
        return {"moduleId": module_id}

    def _reload(self, payload: dict, _result: dict) -> None:
        """After the result: it is installed, whether the mirror runs or not."""
        name = self._installed.pop(payload["sessionId"])
        try:
            self.bus.request("core", "module-reload", {"moduleName": name},
                             timeout=RELOAD_TIMEOUT_S)
        except BusError as e:
            log.warning("%s: the mirror did not load the new version: %s", name, e.code)
