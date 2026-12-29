"""Every JSON endpoint must exist on MQTT, and the HTTP twin must call the
same handler.

The migration keeps both transports alive while the frontend moves over. The
risk that creates is drift: a fix applied to one path and not the other. These
tests pin the two together — if someone adds an HTTP route without an RPC
topic (or vice versa), this fails.
"""

from shared.http import Router


class RecordingClient:
    """Captures what a feature registers on MQTT."""

    def __init__(self):
        self.served = {}
        self.subscribed = {}
        self.published = []

    def serve(self, topic, handler, qos=1):
        self.served[topic] = handler

    def subscribe(self, topic, callback, qos=1):
        self.subscribed[topic] = callback

    def publish(self, topic, payload, retain=False, qos=1):
        self.published.append((topic, payload))


def _http_paths(router: Router):
    return {(method, rx.pattern) for method, rx, _fn in router.routes}


# --------------------------------------------------------------------------- #
# ai_modules — MQTT only, plus the one zip route HTTP must carry
# --------------------------------------------------------------------------- #
def test_ai_modules_exposes_every_operation_on_mqtt(sandbox, monkeypatch):
    from features.ai_modules import constants, mqtt as ai_mqtt

    rec = RecordingClient()
    ai_mqtt.AiModulesMqtt(rec).serve_all()

    expected = {constants.STATUS, constants.LIST, constants.DRAFT_CREATE,
               constants.EDIT_OPEN, constants.MESSAGE, constants.SESSION,
               constants.INSTALL, constants.CONFIG_START,
               constants.CONFIG_MESSAGE, constants.CONFIG_END}
    assert expected == set(rec.served)


def test_ai_modules_http_is_the_zip_route_only(sandbox):
    from features.ai_modules import http as ai_http
    router = Router()
    ai_http.mount(router)
    assert _http_paths(router) == {
        ("GET", "^/module-draft/(?P<name>[^/]+)/?$"),
    }


def test_ai_stream_topic_is_per_session(sandbox):
    from features.ai_modules import constants
    a = constants.stream_topic("draft", "MMM-One")
    b = constants.stream_topic("installed", "MMM-One")
    assert a != b
    assert a.startswith(constants.STREAM)
    # The wildcard the app subscribes to must cover both.
    import paho.mqtt.client as mqtt_lib
    for t in (a, b):
        assert mqtt_lib.topic_matches_sub(constants.STREAM_WILDCARD, t)


def test_agent_events_are_published_to_the_session_topic(sandbox):
    """The agent's token stream is MQTT; payloads keep the SSE event shapes
    so the app's event handling transfers unchanged."""
    from features.ai_modules import constants, mqtt as ai_mqtt

    rec = RecordingClient()
    handler = ai_mqtt.AiModulesMqtt(rec)
    handler._publish_stream("draft", "MMM-Thing", {"type": "text", "text": "hi"})

    assert rec.published == [
        (constants.stream_topic("draft", "MMM-Thing"),
         {"type": "text", "text": "hi"}),
    ]
