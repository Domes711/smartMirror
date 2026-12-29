"""Rules of the AI workshop: creating, editing and installing modules.

The files are here, conversations and the catalog are in `data`. Called by
mqtt.py, calls agent.py and workspace.py. Knows nothing about MQTT,
`request(feature, command, payload)` asks another feature and raises when it
refuses.
"""

import base64
import logging
import mimetypes
import os
import threading
from collections import defaultdict

from features.ai_modules import prompts, templates, workspace
from features.ai_modules.agent import AgentFailed, Answer
from features.ai_modules.constants import MAX_FILE_SIZE, WORKSHOP_TOOLS

log = logging.getLogger(__name__)


class WorkshopError(Exception):
    """Refused. `code` is one of the codes in docs/v1/."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class Workshop:
    def __init__(self, agent, request, stream):
        """stream(session_id, event)"""
        self._agent = agent
        self._request = request
        self._stream = stream
        # One thing at a time in one folder, the others wait.
        self._locks = defaultdict(threading.Lock)

    # ----------------------------------------------------------------------- #
    # drafts
    # ----------------------------------------------------------------------- #
    def create(self, label: str, description: str) -> dict:
        name = workspace.normalize_name(label) if isinstance(label, str) else ""
        if not name or not isinstance(description, str):
            raise WorkshopError("invalidInput")
        session_id = self._request("data", "ai-session-create", {
            "name": name, "description": description})["sessionId"]
        try:
            workspace.create(session_id, name, templates.scaffold(name, description),
                             label=label.strip(), description=description)
        except OSError:
            self._request("data", "ai-session-delete", {"sessionId": session_id})
            raise
        return {"sessionId": session_id, "name": name}

    def edit(self, module_id: int) -> dict:
        module = self._request("data", "catalog-get", {"moduleId": module_id})
        name, session_id = module["moduleName"], module["sessionId"]
        if not module["installed"]:
            raise WorkshopError("moduleNotInstalled")
        if not workspace.installed_folder(name):
            raise WorkshopError("invalidInput")     # comes with MagicMirror
        if session_id is None:
            # With moduleId, otherwise the name would be taken by the module.
            session_id = self._request("data", "ai-session-create", {
                "name": name, "description": module.get("description") or "",
                "moduleId": module_id})["sessionId"]
            self._request("data", "catalog-save", {"moduleName": name, "sessionId": session_id})
        else:
            self._request("data", "ai-session-update", {
                "sessionId": session_id, "status": "draft"})
        with self._locks[session_id]:
            # Edits that were not installed yet are not thrown away.
            if (workspace.draft(session_id) or {}).get("name") != name:
                workspace.copy_from_mirror(session_id, name, module.get("fields") or [])
        return {"sessionId": session_id}

    def delete(self, session_id: int) -> None:
        _check(session_id)
        self._agent.stop(session_id)
        with self._locks[session_id]:
            draft = workspace.draft(session_id)
            workspace.delete(session_id)
        # Already deleted, only `data` did not answer the last time.
        name = draft["name"] if draft else self._request(
            "data", "ai-session-get", {"sessionId": session_id})["session"]["name"]
        if workspace.installed_folder(name):
            self._request("data", "ai-session-update", {
                "sessionId": session_id, "status": "installed"})
        else:
            self._request("data", "ai-session-delete", {"sessionId": session_id})

    def file(self, session_id: int, path: str) -> dict:
        _check(session_id)
        full = workspace.file_path(session_id, path)
        if not full or os.path.getsize(full) > MAX_FILE_SIZE:
            raise WorkshopError("notFound")
        with open(full, "rb") as f:
            data = f.read()
        return {"type": mimetypes.guess_type(full)[0] or "application/octet-stream",
                "data": base64.b64encode(data).decode()}

    # ----------------------------------------------------------------------- #
    # talking to the agent
    # ----------------------------------------------------------------------- #
    def message(self, session_id: int, message: str) -> None:
        """Ends with exactly one `done` or `error`."""
        _check(session_id)
        try:
            with self._locks[session_id]:
                self._answer(session_id, message)
        except Exception as e:  # noqa: BLE001
            log.error("conversation %d: %s: %s", session_id, type(e).__name__, e)
            self._stream(session_id, {"type": "error", "error": "failed"})
        else:
            self._stream(session_id, {"type": "done"})

    def _answer(self, session_id: int, message: str) -> None:
        if not isinstance(message, str) or not message.strip():
            raise WorkshopError("invalidInput")
        session = self._request("data", "ai-session-get", {"sessionId": session_id})["session"]
        folder = workspace.folder_of(session_id)
        if not folder:
            raise WorkshopError("notFound")
        self._request("data", "ai-message-add", {
            "sessionId": session_id, "role": "user", "text": message})
        name = session["name"]

        def ask(prompt: str, resume: str | None) -> Answer:
            return self._agent.run(
                session_id, prompt, folder=folder, tools=WORKSHOP_TOOLS,
                system_prompt=prompts.workshop(
                    name, session.get("description") or "",
                    is_new=not workspace.installed_folder(name)),
                on_event=lambda event: self._stream(session_id, event), resume=resume)

        before = session.get("claudeSessionId")
        try:
            answer = ask(message, before)
        except AgentFailed as e:
            # The CLI deletes old conversations from its disk.
            if not before or "No conversation found" not in str(e):
                raise
            answer = ask(prompts.continued(session.get("messages") or [], message), None)
        self._request("data", "ai-message-add", {
            "sessionId": session_id, "role": "assistant", "text": answer.text})
        self._request("data", "ai-session-update", {
            "sessionId": session_id, "claudeSessionId": answer.claude_session_id})

    # ----------------------------------------------------------------------- #
    # installing
    # ----------------------------------------------------------------------- #
    def install(self, session_id: int) -> tuple[int, str]:
        """The number and the name of the module."""
        _check(session_id)
        with self._locks[session_id]:
            draft = workspace.draft(session_id)
            if not draft:
                raise WorkshopError("notFound")
            try:
                fields = workspace.fields(session_id)
            except ValueError as e:
                log.error("conversation %d: %s", session_id, e)
                raise WorkshopError("invalidInput") from None
            # A module that already was in the catalog keeps its label and
            # description, so they are not sent for it.
            changes = {k: draft[k] for k in ("label", "description") if k in draft}
            if fields is not None:
                changes["fields"] = fields
            name = draft["name"]
            workspace.publish(session_id)
            try:
                module_id = self._request("data", "catalog-save", {
                    "moduleName": name, "sessionId": session_id, **changes})["moduleId"]
            except Exception:
                workspace.take_back(name)
                raise
            workspace.confirm(name)
            self._request("data", "ai-session-update", {
                "sessionId": session_id, "status": "installed"})
            workspace.delete(session_id)
        log.info("%s was installed", name)
        return module_id, name


def _check(session_id) -> None:
    """The number becomes a name of a folder."""
    if not isinstance(session_id, int) or isinstance(session_id, bool) or session_id < 1:
        raise WorkshopError("invalidInput")
