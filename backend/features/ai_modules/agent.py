"""Runs the `claude` CLI. One call is one answer, in one folder.

The agent cannot run commands and its file tools do not leave the folder, both
is done by `--restricted`. Prompts may contain passwords, so they go through
stdin, where other processes do not see them, and are never logged.
"""

import json
import logging
import os
import shutil
import subprocess
import tempfile
import threading
from glob import glob
from typing import NamedTuple

from features.ai_modules.constants import AGENT_TIMEOUT_S, MODEL

log = logging.getLogger(__name__)


class AgentFailed(Exception):
    """No answer. The text is for the log."""


class Answer(NamedTuple):
    text: str
    claude_session_id: str | None


def find_claude() -> str | None:
    """Under systemd PATH does not contain programs installed with nvm."""
    if os.environ.get("CLAUDE_BIN"):
        return os.environ["CLAUDE_BIN"]
    nvm = os.environ.get("NVM_DIR") or os.path.expanduser("~/.nvm")
    installed = sorted(glob(f"{nvm}/versions/node/*/bin/claude"), key=os.path.getmtime)
    return shutil.which("claude") or (installed[-1] if installed else None)


class Agent:
    def __init__(self):
        self._running = {}      # key -> process
        self._lock = threading.Lock()

    def run(self, key, prompt: str, *, folder: str, system_prompt: str, tools: str,
            on_event, resume: str | None = None, remember: bool = True) -> Answer:
        """`on_event` gets every text and used tool as it comes. `key` is for
        stop(). Without `remember` the CLI writes nothing to the disk."""
        program = find_claude()
        if not program:
            raise AgentFailed("the claude CLI is not installed")
        command = [
            program, "--print", "--output-format", "stream-json", "--verbose",
            "--model", MODEL, "--restricted", "--strict-mcp-config",
            "--permission-mode", "dontAsk", "--tools", tools, "--allowedTools", tools,
            "--append-system-prompt", system_prompt]
        if resume:
            command += ["--resume", resume]
        if not remember:
            command.append("--no-session-persistence")
        # The agent has no business with the broker.
        environment = {k: v for k, v in os.environ.items() if not k.startswith("MQTT_")}

        with tempfile.TemporaryFile("w+") as errors:
            process = subprocess.Popen(
                command, cwd=folder, env=environment, text=True, bufsize=1,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors)
            with self._lock:
                self._running[key] = process
            timer = threading.Timer(AGENT_TIMEOUT_S, process.kill)
            timer.daemon = True
            timer.start()
            try:
                return _read_answer(process, prompt, on_event, errors)
            finally:
                timer.cancel()
                process.kill()
                process.wait()
                process.stdout.close()
                with self._lock:
                    if self._running.get(key) is process:
                        del self._running[key]

    def stop(self, key) -> None:
        with self._lock:
            process = self._running.get(key)
        if process:
            process.kill()

    def stop_all(self) -> None:
        for key in list(self._running):
            self.stop(key)


def _read_answer(process, prompt: str, on_event, errors) -> Answer:
    try:
        with process.stdin:
            process.stdin.write(prompt)
    except BrokenPipeError:
        pass    # it ended right away, the reason is below
    texts, session_id, result = [], None, None
    for line in process.stdout:
        try:
            message = json.loads(line)
        except ValueError:
            continue
        session_id = message.get("session_id") or session_id
        match message.get("type"):
            case "assistant" if not message.get("error"):
                for event in _events(message):
                    if event["type"] == "text":
                        texts.append(event["text"])
                    on_event(event)
            case "result":
                result = message
    code = process.wait()
    if result is None:
        errors.seek(0)
        raise AgentFailed(f"ended with code {code}: {errors.read()[-500:].strip()}")
    if result.get("is_error") or result.get("subtype") != "success":
        raise AgentFailed(f"{result.get('subtype')}: {str(result.get('result'))[:500]}")
    return Answer("\n\n".join(texts), session_id)


def _events(message: dict):
    for block in (message.get("message") or {}).get("content") or []:
        match block.get("type"):
            case "text" if block.get("text"):
                yield {"type": "text", "text": block["text"]}
            case "tool_use":
                used = block.get("input") or {}
                path = used.get("file_path") or used.get("path") or ""
                yield {"type": "tool", "tool": block.get("name") or "",
                       "file": os.path.basename(str(path))}
