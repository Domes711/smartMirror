"""The workflows from docs/v1/workflows.html, and a way to turn one variant
into a test of one feature.

    replay(broker, "sensoff", "radar", feature="radar")

sends the feature everything it receives in the variant and checks that it
sends what the workflow says: the same topics in the same order, with the same
keys and types. Only data/event/changed may come sooner or later, the workflows
show it once at the end. Numbers and texts in the workflows are only examples, so their
values are not compared, except for those in EXACT, null and true/false.
"""

import json
import os
import time
import uuid

from shared import topics
from shared.paths import REPO_ROOT

PATH = os.path.join(REPO_ROOT, "docs", "v1", "workflows.html")
START = '<script type="application/json" id="workflow-data">'

# Texts that are a choice, not an example.
EXACT = ("status", "error", "mode", "what", "phase", "type", "role")
ELLIPSIS = "…"     # "some text" in the workflows
# Objects whose keys belong to modules or devices, so they can be anything.
FREE_KEYS = ("values", "moduleConfig")
CHANGED = topics.event("data", "changed")


def load() -> dict:
    with open(PATH, encoding="utf-8") as f:
        html = f.read()
    start = html.index(START) + len(START)
    return json.loads(html[start:html.index("</script>", start)])


DATA = load()


def workflows() -> list[dict]:
    return [w for group in DATA["groups"] for w in group["workflows"]]


def variant(workflow_id: str, name: str = "") -> dict:
    for w in workflows():
        if w["id"] == workflow_id:
            for v in w["variants"]:
                if v["name"] == name:
                    return v
            raise KeyError(f"{workflow_id} has no variant {name!r}, it has "
                           f"{[v['name'] for v in w['variants']]}")
    raise KeyError(f"no workflow {workflow_id!r}")


def messages():
    """(workflow id, variant name, sender, message) for every message."""
    for w in workflows():
        for v in w["variants"]:
            for step in v["steps"]:
                for message in step.get("messages", []):
                    yield w["id"], v["name"], step["from"], message


# --------------------------------------------------------------------------- #
# comparing a message with its example
# --------------------------------------------------------------------------- #
def _shape_key(topic: str, payload: dict) -> tuple:
    pattern = next((p for p in topics.all_topics() if topics.matches(p, topic)), topic)
    return pattern, payload.get("status")


def _collect_keys(value, path: tuple, known: dict) -> None:
    if isinstance(value, dict):
        known.setdefault(path, set()).update(value)
        for key, item in value.items():
            _collect_keys(item, (*path, key), known)
    elif isinstance(value, list):
        for item in value:
            _collect_keys(item, (*path, "[]"), known)


def _known_keys() -> dict:
    """Keys each topic has anywhere in the workflows. Some examples show only
    the part that matters for them, for instance display/state."""
    known = {}
    for _, _, _, m in messages():
        _collect_keys(m["data"], (_shape_key(m["topic"], m["data"]),), known)
    return known


KNOWN_KEYS = _known_keys()


def differences(topic: str, expected: dict, actual: dict) -> list[str]:
    """What is wrong with a message, empty when it matches the example."""
    return list(_compare(expected, actual, (_shape_key(topic, expected),), ""))


def _compare(expected, actual, path: tuple, name: str):
    where = name or "the message"
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            yield f"{where} is not an object"
            return
        if path[-1] in FREE_KEYS:
            return
        for key in sorted(set(expected) - set(actual)):
            yield f"{where} has no {key!r}"
        for key in sorted(set(actual) - KNOWN_KEYS.get(path, set())):
            yield f"{where} has an extra {key!r}"
        for key in expected:
            if key in actual:
                yield from _compare(expected[key], actual[key], (*path, key),
                                    f"{name}.{key}".lstrip("."))
    elif isinstance(expected, list):
        if not isinstance(actual, list):
            yield f"{where} is not a list"
        elif bool(expected) != bool(actual):
            yield f"{where} should {'not ' if expected else ''}be empty"
        else:
            for i, item in enumerate(actual):
                yield from _compare(expected[min(i, len(expected) - 1)], item,
                                    (*path, "[]"), f"{name}[{i}]")
    elif expected is None or isinstance(expected, bool) or (
            path[-1] in EXACT and expected != ELLIPSIS):
        if type(actual) is not type(expected) or actual != expected:
            yield f"{where} is {actual!r}, not {expected!r}"
    elif isinstance(expected, str):
        if not isinstance(actual, str):
            yield f"{where} is not a text"
    elif isinstance(actual, bool) or not isinstance(actual, (int, float)):
        yield f"{where} is not a number"


# --------------------------------------------------------------------------- #
# replaying
# --------------------------------------------------------------------------- #
def replay(broker, workflow_id: str, variant_name: str = "", *, feature: str,
           start=None, work: dict | None = None, ignore: tuple = (),
           timeout: float = 5) -> list:
    """Play one variant for one feature. Returns the messages it sent.

    start: called first, for workflows that begin with the start of the
           feature. Otherwise the feature must already be running.
    work:  {title of a step without an arrow: function}, for what does not
           come from the broker, for example time that has to pass.
    ignore: topics the feature sends too, but another workflow describes them.
    """
    return _Replay(broker, feature, f"{workflow_id} / {variant_name or '-'}",
                   ignore, timeout).run(variant(workflow_id, variant_name)["steps"],
                                start, dict(work or {}))


class _Replay:
    def __init__(self, broker, feature, name, ignore, timeout):
        self.ignore = (*ignore, CHANGED)
        self.broker, self.feature, self.name = broker, feature, name
        self.timeout = timeout
        self.expected = []     # examples of what the feature should have sent
        self.changes = []      # the same for data/event/changed
        self.checked = 0       # how many of them were already compared
        self.request_ids = {}  # requestId in the workflow -> the real one

    def run(self, steps, start, work) -> list:
        self.broker.settle(self.timeout)
        self.first = len(self.broker.sent)
        if start:
            start()
        for step in steps:
            if step["type"] == "work":
                if step["title"] in work:
                    self.check()
                    work.pop(step["title"])()
                continue
            for message in step["messages"]:
                if step["from"] == self.feature:
                    (self.changes if message["topic"] == CHANGED
                     else self.expected).append(message)
                elif self.feature in message["to"]:
                    self.check()
                    self.broker.publish(message["topic"],
                                        self.with_real_id(message["data"]))
        assert not work, f"{self.name}: no such step: {list(work)}"
        self.check()
        self.broker.settle(self.timeout)
        extra = self.sent()[len(self.expected):]
        assert not extra, (f"{self.name}: {self.feature} sent something extra: "
                           f"{[m.topic for m in extra]}")
        expected = {m["data"]["what"] for m in self.changes}
        actual = {m.payload["what"] for m in self.all_sent() if m.topic == CHANGED}
        assert actual == expected, (
            f"{self.name}: changed is {sorted(actual)}, not {sorted(expected)}")
        return self.all_sent()

    def all_sent(self) -> list:
        return [m for m in self.broker.sent[self.first:] if m.sender == self.feature]

    def sent(self) -> list:
        return [m for m in self.all_sent() if m.topic not in self.ignore]

    def with_real_id(self, payload: dict) -> dict:
        """Every replay uses new requestIds, a repeated one would be ignored."""
        if "requestId" not in payload:
            return payload
        example = payload["requestId"]
        real = self.request_ids.setdefault(example, f"{example}-{uuid.uuid4().hex}")
        return {**payload, "requestId": real}

    def check(self) -> None:
        """Wait for everything expected so far and compare it. Not until the
        feature is idle, it may be waiting for an answer sent later."""
        deadline = time.monotonic() + self.timeout
        while len(self.sent()) < len(self.expected):
            assert time.monotonic() < deadline, (
                f"{self.name}: {self.feature} did not send "
                f"{self.expected[len(self.sent())]['topic']}, "
                f"it sent {[m.topic for m in self.sent()]}")
            time.sleep(0.002)
        for example, message in list(zip(self.expected, self.sent()))[self.checked:]:
            assert message.topic == example["topic"], (
                f"{self.name}: {self.feature} sent {message.topic}, "
                f"the workflow says {example['topic']}")
            self.check_request_id(example["data"], message)
            problems = differences(example["topic"], example["data"], message.payload)
            assert not problems, f"{self.name}: {message.topic}: {'; '.join(problems)}"
        self.checked = len(self.expected)

    def check_request_id(self, example: dict, message) -> None:
        if "requestId" not in example:
            return
        actual = message.payload.get("requestId")
        # The feature makes its own requestId for its own commands.
        if topics.kind(message.topic) == "command":
            self.request_ids[example["requestId"]] = actual
        assert actual and actual == self.request_ids.get(example["requestId"]), (
            f"{self.name}: {message.topic}: wrong requestId")
