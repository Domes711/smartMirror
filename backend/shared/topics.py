"""All MQTT topics of the mirror. No topic is written as text anywhere else.

A topic is `smartmirror/{feature}/{kind}` or `smartmirror/{feature}/{kind}/{name}`.
Who sends what to whom is in docs/v1/workflows.html, the table below has to
match it. A topic that is not in the table cannot be created, so a typo ends
with an error instead of a message nobody receives.
"""

from typing import NamedTuple

PREFIX = "smartmirror"

KINDS = ("online", "config", "state", "command", "result", "event", "stream")
# The broker keeps the last message of these and gives it to whoever connects.
RETAINED = ("online", "config", "state")


class Feature(NamedTuple):
    """What a feature has, `online` aside, that belongs to all of them.

    In `states` and `streams` an empty name is the topic without a name, and
    `+` stands for a part that is known only at runtime.
    """
    config: bool = False
    states: tuple = ("",)
    commands: tuple = ()    # sent without waiting for an answer
    requests: tuple = ()    # commands that are answered with a result
    events: tuple = ()
    streams: tuple = ()


FEATURES = {
    "data": Feature(
        states=("profiles",),
        requests=(
            "config-get", "config-save", "config-reset",
            "profile-create", "profile-update", "profile-delete",
            "message-add", "message-list", "message-delete",
            "scenes-get", "scenes-save",
            "profile-module-add", "profile-module-update", "profile-module-remove",
            "catalog-list", "catalog-get", "catalog-save", "module-uninstall",
            "ai-session-list", "ai-session-get", "ai-session-create",
            "ai-session-update", "ai-session-delete", "ai-message-add"),
        events=("changed",)),
    "presence": Feature(),
    "radar": Feature(
        config=True, commands=("active", "stream", "calibrate"), streams=("",)),
    "distance": Feature(
        config=True, commands=("active", "stream"), streams=("",)),
    "display": Feature(config=True, commands=("active",)),
    "camera": Feature(
        config=True, states=("", "photos", "training"),
        commands=("mode", "train"),
        requests=("photo-put", "photo-capture", "photo-get", "photo-delete",
                  "photos-delete"),
        events=("recognition", "gesture")),
    "mic": Feature(config=True, commands=("active",), requests=("record",)),
    "speaker": Feature(config=True),
    "core": Feature(
        config=True, commands=("active", "preview", "message-hide"),
        requests=("message", "module-load", "module-reload")),
    "scenes": Feature(config=True),
    "modules": Feature(
        states=("", "install/+"), commands=("install",),
        requests=("uninstall", "description", "asset-get")),
    "ai_modules": Feature(
        commands=("message", "setup-start", "setup-message", "setup-end"),
        requests=("draft-create", "draft-delete", "edit-open", "install",
                  "file-get"),
        streams=("+", "setup/+")),
}


# Commands that tell a pretend device what it should see. They exist only for
# development with MIRROR_FAKE_HARDWARE=1 and are not part of the contract.
FAKE_COMMANDS = {
    "radar": ("pretend",),
    "distance": ("pretend",),
    "camera": ("pretend",),     # only fingers, faces are real
}

# Uses the bus, but has no topics of its own.
GATEWAY = "gateway"


# --------------------------------------------------------------------------- #
# making topics
# --------------------------------------------------------------------------- #
def online(feature: str) -> str:
    return _topic(feature, "online", "", ("",))


def config(feature: str) -> str:
    return _topic(feature, "config", "set", ("set",) if _table(feature).config else ())


def state(feature: str, name: str = "") -> str:
    return _topic(feature, "state", name, _table(feature).states)


def command(feature: str, name: str) -> str:
    table = _table(feature)
    return _topic(feature, "command", name, table.commands + table.requests
                  + FAKE_COMMANDS.get(feature, ()))


def result(feature: str, name: str) -> str:
    """Also for `commands`: whoever sends one with a requestId gets an answer."""
    table = _table(feature)
    return _topic(feature, "result", name, table.commands + table.requests
                  + FAKE_COMMANDS.get(feature, ()))


def event(feature: str, name: str) -> str:
    return _topic(feature, "event", name, _table(feature).events)


def stream(feature: str, name: str = "") -> str:
    return _topic(feature, "stream", name, _table(feature).streams)


def pattern(feature: str, kind: str, name: str = "") -> str:
    """For subscriptions, with `+` for any feature or any name."""
    return "/".join(part for part in (PREFIX, feature, kind, name) if part)


def all_commands(feature: str) -> str:
    """The subscription of a feature to its own commands."""
    return pattern(feature, "command", "+")


def _table(feature: str) -> Feature:
    if feature not in FEATURES:
        raise ValueError(f"unknown feature: {feature}")
    return FEATURES[feature]


def _topic(feature: str, kind: str, name: str, allowed: tuple) -> str:
    if feature not in FEATURES or not any(matches(a, name) for a in allowed):
        raise ValueError(f"no such topic: {feature}/{kind}/{name}")
    return pattern(feature, kind, name)


# --------------------------------------------------------------------------- #
# reading topics
# --------------------------------------------------------------------------- #
def feature(topic: str) -> str:
    return topic.split("/")[1]


def kind(topic: str) -> str:
    return topic.split("/")[2]


def matches(pattern: str, topic: str) -> bool:
    """`+` in the pattern stands for any one part. `#` is not used here."""
    wanted, parts = pattern.split("/"), topic.split("/")
    return len(wanted) == len(parts) and all(
        w == p or (w == "+" and p != "") for w, p in zip(wanted, parts))


def is_request(feature: str, name: str) -> bool:
    """Whether a command is answered with a result."""
    return name in _table(feature).requests


def all_topics() -> set[str]:
    """Everything from the table, with `+` where the name is not fixed."""
    topics = set()
    for name, f in FEATURES.items():
        topics.add(online(name))
        if f.config:
            topics.add(config(name))
        topics |= {state(name, s) for s in f.states}
        topics |= {command(name, c) for c in f.commands + f.requests}
        topics |= {result(name, r) for r in f.requests}
        topics |= {event(name, e) for e in f.events}
        topics |= {stream(name, s) for s in f.streams}
    return topics
