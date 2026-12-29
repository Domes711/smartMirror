"""The gateway as the app sees it: real HTTP, a broker in memory."""

import base64
import http.client
import json
import threading

import pytest

from features.display.fake_driver import FakeDriver
from features.display.mqtt import DisplayMqtt
from features.gateway import service as gateway_service
from features.gateway.constants import ALLOWED, LIVE, MAX_BODY_SIZE, STATUS_OF_ERROR
from features.gateway.http import make_server
from features.gateway.mqtt import GatewayMqtt
from features.gateway.service import Live
from shared import topics
from shared.bus import Bus, BusError
from shared.tests.fake_broker import FakeBroker

JSON = {"Content-Type": "application/json"}


@pytest.fixture
def broker():
    return FakeBroker()


@pytest.fixture
def make(broker):
    buses = []

    def create(feature):
        buses.append(Bus(feature, connection=broker.connection))
        return buses[-1]
    yield create
    for bus in buses:
        bus.stop()


@pytest.fixture
def port(make, broker):
    gateway = GatewayMqtt(make("gateway"), Live())
    server = make_server("127.0.0.1", 0, gateway)
    threading.Thread(target=server.serve_forever, args=[0.01], daemon=True).start()
    gateway.start()
    broker.settle()
    yield server.server_address[1]
    gateway.live.close_all()
    server.shutdown()
    server.server_close()


@pytest.fixture
def request_(port):
    """`request_(method, path, body)` returns (status, body)."""
    def run(method, path, body=None, headers=JSON):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        text = body if isinstance(body, (str, bytes, type(None))) else json.dumps(body)
        connection.request(method, path, text, headers)
        response = connection.getresponse()
        run.headers = response.headers
        result = response.status, json.loads(response.read())
        connection.close()
        return result
    return run


@pytest.fixture
def watch(port):
    """`watch()` opens /api/live and returns a function that reads one event."""
    connections = []

    def start():
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        connection.request("GET", "/api/live")
        connections.append(connection)
        response = connection.getresponse()
        assert response.headers["Content-Type"].startswith("text/event-stream")

        def read():
            kind = response.readline().decode().removeprefix("event: ").strip()
            data = response.readline().decode().removeprefix("data: ")
            response.readline()
            return kind, json.loads(data)
        return read
    yield start
    for connection in connections:
        connection.close()


@pytest.fixture
def data(make, broker):
    """A `data` that saves everything except the name `taken`."""
    def create(payload):
        if payload.get("name") == "taken":
            raise BusError("nameTaken")
        return {"profileId": 2}
    bus = make("data")
    bus.on_command("profile-create", create)
    bus.on_command("config-save", lambda _p: None)
    bus.start()
    broker.settle()
    return bus


# --------------------------------------------------------------------------- #
# commands
# --------------------------------------------------------------------------- #
def test_a_command_returns_its_result(request_, data):
    assert request_("POST", "/api/data/profile-create", {"name": "Eva"}) == (200, {"profileId": 2})
    assert request_("POST", "/api/data/config-save", {}) == (200, {})


def test_a_refused_command_returns_the_code(request_, data):
    assert request_("POST", "/api/data/profile-create", {"name": "taken"}) == (
        409, {"error": "nameTaken"})


def test_a_command_without_a_result(request_, make, broker):
    DisplayMqtt(make("display"), FakeDriver()).start()
    broker.settle()
    assert request_("POST", "/api/display/active", {"active": True}) == (202, {})
    broker.settle()
    assert broker.payloads(topics.state("display"))[-1]["active"] is True


def test_a_feature_that_does_not_run_is_refused_at_once(request_, broker, data):
    broker.crash("data")
    broker.settle()
    before = len(broker.sent)
    assert request_("POST", "/api/data/config-save", {}) == (503, {"error": "offline"})
    assert len(broker.sent) == before


def test_without_the_broker_everything_is_offline(request_, broker, data):
    broker.shut_down()
    broker.settle()
    assert request_("POST", "/api/data/config-save", {}) == (503, {"error": "offline"})
    broker.start_again()
    broker.settle()
    assert request_("POST", "/api/data/config-save", {})[0] == 200


def test_a_feature_that_does_not_answer(request_, make, broker, monkeypatch):
    monkeypatch.setattr(gateway_service, "RESULT_TIMEOUT_S", 0.05)
    make("data").start()      # online, but without commands
    broker.settle()
    assert request_("POST", "/api/data/config-save", {}) == (504, {"error": "timeout"})


@pytest.mark.parametrize("path", [
    "/api/data/catalog-save", "/api/toaster/active", "/api/data/", "/api/data",
    "/api/data/config-save/more", "/data/config-save", "/", "/api/+/config-save"])
def test_anything_not_on_the_list_is_refused(request_, broker, data, path):
    before = len(broker.sent)
    assert request_("POST", path, {}) == (404, {"error": "notFound"})
    assert len(broker.sent) == before


@pytest.mark.parametrize("status,body,headers", [
    (400, "{", JSON), (400, "[]", JSON), (400, "", JSON),
    (400, {"requestId": "a1"}, JSON),
    (415, "{}", {"Content-Type": "text/plain"}), (415, "{}", {}),
    (413, " " * (MAX_BODY_SIZE + 1), JSON),
    (413, "{}", {**JSON, "Content-Length": str(10 ** 12)}),
    (413, "{}", {**JSON, "Content-Length": "-1"}),
    (411, "{}", {**JSON, "Content-Length": "x"}),
])
def test_a_wrong_body_is_refused(request_, data, status, body, headers):
    assert request_("POST", "/api/data/config-save", body, headers) == (
        status, {"error": "invalidInput"})


def test_another_website_cannot_use_the_gateway(request_, data):
    request_("POST", "/api/data/config-save", {})
    assert "Access-Control-Allow-Origin" not in request_.headers


def test_the_table_of_commands_and_errors_is_correct():
    for feature, commands in ALLOWED.items():
        for command in commands:
            topics.command(feature, command)      # raises when it does not exist
    assert STATUS_OF_ERROR["cameraOffline"] == 503


# --------------------------------------------------------------------------- #
# live
# --------------------------------------------------------------------------- #
def test_live_starts_with_everything_known(watch, broker, data):
    data.state({"profiles": []}, name="profiles")
    broker.settle()
    kind, values = watch()()
    assert kind == "snapshot"
    assert values == {topics.online("data"): {"online": True},
                      topics.state("data", "profiles"): {"profiles": []}}


def test_every_app_sees_the_changes(watch, broker, data):
    apps = [watch(), watch()]
    for read in apps:
        read()
    broker.crash("data")
    for read in apps:
        assert read() == ("message", {"topic": topics.online("data"),
                                      "payload": {"online": False}})


def test_live_never_shows_passwords_or_results(watch, request_, broker, data):
    read = watch()
    read()
    broker.publish(topics.config("scenes"), {"password": "secret"})
    request_("POST", "/api/data/profile-create", {"name": "Eva"})
    data.event("changed", {"what": "scenes"})
    broker.settle()
    # The first thing that arrives is what was sent last.
    assert read() == ("message", {"topic": topics.event("data", "changed"),
                                  "payload": {"what": "scenes"}})


def test_no_live_pattern_matches_the_scenes_or_a_result():
    for topic in (topics.config("scenes"), topics.result("data", "scenes-get"),
                  topics.command("data", "profile-module-add"),
                  topics.stream("ai_modules", "setup/x1")):
        assert not any(topics.matches(pattern, topic) for pattern in LIVE)


# --------------------------------------------------------------------------- #
# photos
# --------------------------------------------------------------------------- #
@pytest.fixture
def photo_camera(make, broker):
    def get(payload):
        if payload["photoId"] != "k3f9x2":
            raise BusError("notFound")
        return {"type": "image/jpeg", "data": base64.b64encode(b"JPEG").decode()}
    bus = make("camera")
    bus.received = []
    bus.on_command("photo-get", get)
    bus.on_command("photo-put", lambda p: bus.received.append(len(p["data"])) or {"photoId": "a"})
    bus.start()
    broker.settle()
    return bus


def test_a_photo_is_an_ordinary_picture(port, photo_camera):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    connection.request("GET", "/api/photos/k3f9x2")
    response = connection.getresponse()
    assert (response.status, response.headers["Content-Type"], response.read()) == (
        200, "image/jpeg", b"JPEG")
    connection.close()


def test_a_photo_that_cannot_be_shown(request_, broker, photo_camera):
    assert request_("GET", "/api/photos/other")[0] == 404
    assert request_("GET", "/api/photos/k3f9x2", headers={"Sec-Fetch-Site": "cross-site"})[0] == 404
    broker.crash("camera")
    broker.settle()
    assert request_("GET", "/api/photos/k3f9x2") == (503, {"error": "offline"})


def test_only_a_photo_can_be_large(request_, photo_camera, data):
    large = {"profileId": 2, "data": "x" * (MAX_BODY_SIZE + 1)}
    assert request_("POST", "/api/camera/photo-put", large)[0] == 200
    assert photo_camera.received == [MAX_BODY_SIZE + 1]
    assert request_("POST", "/api/data/config-save", large)[0] == 413


# --------------------------------------------------------------------------- #
# live picture
# --------------------------------------------------------------------------- #
@pytest.fixture
def camera_picture(monkeypatch):
    from features.camera.http import make_server as make_camera_server
    from features.camera.picture import Picture
    picture = Picture()
    server = make_camera_server("127.0.0.1", 0, picture)
    threading.Thread(target=server.serve_forever, args=[0.01], daemon=True).start()
    monkeypatch.setenv("CAMERA_PORT", str(server.server_address[1]))
    monkeypatch.setenv("MIRROR_FAKE_HARDWARE", "1")
    yield picture
    server.shutdown()
    server.server_close()


def test_the_live_picture_goes_through_the_gateway(port, camera_picture):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    connection.request("GET", "/api/camera/stream")
    response = connection.getresponse()
    assert response.headers["Content-Type"].startswith("multipart/x-mixed-replace")
    while not camera_picture.is_watched:
        pass
    camera_picture.write(b"JPEG1")
    assert response.read(61).endswith(b"JPEG1")
    connection.close()


def test_the_live_picture_is_refused(request_, camera_picture, monkeypatch):
    assert request_("GET", "/api/camera/stream", headers={"Sec-Fetch-Site": "cross-site"})[0] == 404
    monkeypatch.setenv("CAMERA_PORT", "1")
    assert request_("GET", "/api/camera/stream") == (503, {"error": "cameraOffline"})
    monkeypatch.delenv("MIRROR_FAKE_HARDWARE")
    assert request_("GET", "/api/camera/stream")[0] == 404


# --------------------------------------------------------------------------- #
# the preview of the AI workshop
# --------------------------------------------------------------------------- #
def test_a_preview_runs_without_access_to_the_gateway(port, make, broker, request_):
    bus = make("ai_modules")
    asked = []

    def get(payload):
        asked.append(payload)
        return {"type": "text/html", "data": base64.b64encode(b"<p>").decode()}
    bus.on_command("file-get", get)
    bus.start()
    broker.settle()
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    # What a sandboxed page sends when it loads its own script.
    connection.request("GET", "/api/ai/3/files/a%20b/demo.html", headers={"Sec-Fetch-Site": "cross-site"})
    response = connection.getresponse()
    assert (response.status, response.read()) == (200, b"<p>")
    assert response.headers["Content-Security-Policy"] == "sandbox allow-scripts"
    assert asked == [{"sessionId": 3, "path": "a b/demo.html"}]
    assert request_("GET", "/api/ai/x/files/demo.html")[0] == 404
