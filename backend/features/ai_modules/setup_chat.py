"""Setting up a module by talking to the agent.

The chat may contain passwords. It is only in memory, the agent gets all of it
with every message and can only read files of the module.
"""

import json
import logging
import re
import threading

from features.ai_modules import prompts, workspace
from features.ai_modules.constants import CHAT_ID, MAX_SETUP_CHATS, SETUP_TOOLS

log = logging.getLogger(__name__)

_CONFIG = re.compile(r"<config>(.*?)</config>", re.S)
_CONFIG_WITHOUT_END = re.compile(r"<config>.*\Z", re.S)


class _Chat:
    def __init__(self, module: dict):
        self.module = module
        self.said = []          # (who, text)
        self.answering = threading.Lock()


class SetupChats:
    def __init__(self, agent, request, stream):
        """stream(chat_id, event)"""
        self._agent = agent
        self._request = request
        self._stream = stream
        self._chats = {}
        self._lock = threading.Lock()

    def start(self, chat_id: str, module_id: int) -> None:
        def begin():
            module = self._request("data", "catalog-get", {"moduleId": module_id})
            with self._lock:
                self._chats.pop(chat_id, None)
                while len(self._chats) >= MAX_SETUP_CHATS:
                    self._chats.pop(next(iter(self._chats)))
                self._chats[chat_id] = _Chat(module)
            self._answer(chat_id, prompts.SETUP_START)
        self._guarded(chat_id, begin)

    def message(self, chat_id: str, message: str) -> None:
        self._guarded(chat_id, lambda: self._answer(chat_id, message))

    def end(self, chat_id: str) -> None:
        with self._lock:
            self._chats.pop(chat_id, None)
        self._agent.stop(("setup", chat_id))

    def _guarded(self, chat_id: str, function) -> None:
        """Whatever happens, the app learns that the answer ended."""
        if not isinstance(chat_id, str) or not CHAT_ID.fullmatch(chat_id):
            log.warning("a setup chat with a wrong number")
            return
        try:
            function()
        except Exception as e:  # noqa: BLE001
            # Without its text, it could quote what people wrote.
            log.error("setup chat: %s", type(e).__name__)
            self._stream(chat_id, {"type": "error", "error": "failed"})
        else:
            self._stream(chat_id, {"type": "done"})

    def _answer(self, chat_id: str, message: str) -> None:
        if not isinstance(message, str) or not message.strip():
            raise ValueError("empty message")
        chat = self._chats[chat_id]
        with chat.answering:
            chat.said.append(("USER", message))

            def on_event(event: dict) -> None:
                if event["type"] == "text":
                    event = {**event, "text": without_config(event["text"])}
                    if not event["text"]:
                        return
                self._stream(chat_id, event)

            answer = self._agent.run(
                ("setup", chat_id), prompts.transcript(chat.said),
                folder=workspace.any_folder(chat.module["moduleName"]),
                system_prompt=prompts.setup(chat.module), tools=SETUP_TOOLS,
                on_event=on_event, remember=False)
            chat.said.append(("YOU", answer.text))
        config = config_of(answer.text)
        if config:
            self._stream(chat_id, {"type": "config", **config})


def without_config(text: str) -> str:
    """What the person sees."""
    return _CONFIG_WITHOUT_END.sub("", _CONFIG.sub("", text)).strip()


def config_of(text: str) -> dict | None:
    """The last block with values, None when there is none or it is wrong."""
    blocks = _CONFIG.findall(text)
    try:
        found = json.loads(blocks[-1]) if blocks else None
    except ValueError:
        return None
    if not isinstance(found, dict) or not isinstance(found.get("values"), dict):
        return None
    return {"values": found["values"], "ready": found.get("ready") is True}
