"""Running the CLI. A small script stands for it."""

import json
import os
import threading
import time

import pytest

from features.ai_modules.agent import Agent, AgentFailed


@pytest.fixture
def claude(tmp_path, monkeypatch):
    """claude(lines, code): a CLI that writes the lines and what it got."""
    program = tmp_path / "claude"
    monkeypatch.setenv("CLAUDE_BIN", str(program))
    monkeypatch.setenv("MQTT_PASSWORD", "broker-secret")

    def make(*lines, code=0, more=""):
        body = "\n".join(f"print({json.dumps(json.dumps(line))}, flush=True)" for line in lines)
        program.write_text(
            "#!/usr/bin/env python3\nimport json, os, sys, time\n"
            f"json.dump({{'args': sys.argv[1:], 'prompt': sys.stdin.read(), 'folder': os.getcwd(),"
            f" 'env': list(os.environ)}}, open({str(tmp_path / 'got')!r}, 'w'))\n"
            f"{body}\n{more}\nprint('why', file=sys.stderr)\nsys.exit({code})\n")
        program.chmod(0o755)
        return lambda: json.loads((tmp_path / "got").read_text())
    return make


def said(*blocks):
    return {"type": "assistant", "session_id": "s1", "message": {"content": list(blocks)}}


DONE = {"type": "result", "subtype": "success", "is_error": False, "session_id": "s1"}


def run(folder, agent=None, events=None, **options):
    return (agent or Agent()).run(
        3, "my password", folder=str(folder), system_prompt="rules", tools="Read",
        on_event=(events if events is not None else []).append, **options)


def test_an_answer(claude, tmp_path):
    got = claude(said({"type": "text", "text": "One"}),
                 said({"type": "tool_use", "name": "Edit", "input": {"file_path": "/a/b/x.js"}},
                      {"type": "thinking", "thinking": ""}),
                 said({"type": "text", "text": "Two"}), DONE)
    events = []
    assert run(tmp_path, events=events) == ("One\n\nTwo", "s1")
    assert events == [{"type": "text", "text": "One"},
                      {"type": "tool", "tool": "Edit", "file": "x.js"},
                      {"type": "text", "text": "Two"}]
    assert got()["prompt"] == "my password"
    assert "my password" not in got()["args"] and "--restricted" in got()["args"]
    assert "MQTT_PASSWORD" not in got()["env"]
    assert os.path.realpath(got()["folder"]) == os.path.realpath(tmp_path)


def test_memory_of_the_agent(claude, tmp_path):
    got = claude(DONE)
    run(tmp_path, resume="s0")
    assert got()["args"][-2:] == ["--resume", "s0"]
    run(tmp_path, remember=False)
    assert got()["args"][-1] == "--no-session-persistence"


@pytest.mark.parametrize("lines,code,reason", [
    ([], 1, "why"), ([said({"type": "text", "text": "x"})], 0, "code 0"),
    ([{**DONE, "is_error": True, "result": "Please run /login"}], 1, "/login"),
    ([{**DONE, "subtype": "error_max_turns"}], 0, "max_turns")])
def test_a_failure_says_why(claude, tmp_path, lines, code, reason):
    claude(*lines, code=code)
    with pytest.raises(AgentFailed, match=reason):
        run(tmp_path)


def test_without_the_cli(monkeypatch, tmp_path):
    monkeypatch.setattr("features.ai_modules.agent.find_claude", lambda: None)
    with pytest.raises(AgentFailed):
        run(tmp_path)


def test_a_working_agent_can_be_stopped(claude, tmp_path):
    claude(more="time.sleep(30)")
    agent, start = Agent(), time.monotonic()
    threading.Timer(0.5, agent.stop_all).start()
    with pytest.raises(AgentFailed):
        run(tmp_path, agent)
    assert time.monotonic() - start < 5
