"""Bus: the rules for every message, on a broker in memory."""

import logging
import threading

import pytest

from shared import topics
from shared.bus import REMEMBERED_RESULT_SIZE, REMEMBERED_RESULTS, Bus, BusError
from shared.tests.fake_broker import FakeBroker

RADAR_ONLINE = topics.online("radar")
RADAR_STATE = topics.state("radar")
SAVE = topics.command("data", "config-save")
SAVED = topics.result("data", "config-save")


@pytest.fixture
def broker():
    return FakeBroker()


@pytest.fixture
def make(broker):
    """`make(feature)` - a Bus on the broker, stopped after the test."""
    buses = []

    def create(feature):
        buses.append(Bus(feature, connection=broker.connection))
        return buses[-1]
    yield create
    for bus in buses:
        bus.stop()


@pytest.fixture
def data(make, broker):
    """`data` that records the settings it was asked to save."""
    bus = make("data")
    bus.saved = []
    bus.on_command("config-save", bus.saved.append)
    bus.start()
    broker.settle()
    return bus


# --------------------------------------------------------------------------- #
# start, stop, outages
# --------------------------------------------------------------------------- #
def test_online_comes_first_and_then_the_states(make, broker):
    bus = make("radar")
    bus.state({"active": True, "present": False})
    bus.start()
    broker.settle()
    assert [(m.topic, m.payload, m.retain) for m in broker.sent] == [
        (RADAR_ONLINE, {"online": True}, True),
        (RADAR_STATE, {"active": True, "present": False}, True)]


def test_a_crash_sends_the_last_will(make, broker):
    make("radar").start()
    broker.settle()
    broker.crash("radar")
    broker.settle()
    assert broker.payloads(RADAR_ONLINE) == [{"online": True}, {"online": False}]


def test_a_normal_stop_says_offline(make, broker):
    bus = make("radar")
    bus.start()
    broker.settle()
    bus.stop()
    broker.settle()
    assert broker.payloads(RADAR_ONLINE)[-1] == {"online": False}


def test_after_a_restart_of_the_broker_everything_is_sent_again(make, broker):
    bus = make("data")
    bus.state({"profiles": []}, name="profiles")
    bus.config("radar", {"xOffset": 0})
    bus.start()
    broker.settle()
    broker.shut_down()
    broker.settle()
    bus.config("radar", {"xOffset": 5})      # changed during the outage
    bus.event("changed", {"what": "scenes"})
    broker.settle()
    broker.sent.clear()
    broker.start_again()
    broker.settle()
    assert [(m.topic, m.payload) for m in broker.sent] == [
        (topics.online("data"), {"online": True}),
        (topics.state("data", "profiles"), {"profiles": []}),
        (topics.config("radar"), {"xOffset": 5})]


def test_a_feature_works_again_after_a_restart_of_the_broker(make, broker, data):
    broker.shut_down()
    broker.start_again()
    broker.settle()
    broker.publish(SAVE, {"requestId": "a1"})
    broker.settle()
    assert broker.payloads(SAVED) == [{"requestId": "a1", "status": "done"}]


def test_the_gateway_does_not_say_it_is_online(make, broker):
    bus = make("gateway")
    bus.start()
    broker.settle()
    broker.crash("gateway")
    broker.settle()
    assert broker.sent == []


def test_a_feature_learns_that_the_broker_disappeared(make, broker):
    lost = []
    bus = make("gateway")
    bus.on_lost(lambda: lost.append(1))
    bus.start()
    broker.settle()
    broker.shut_down()
    broker.settle()
    assert lost == [1]


# --------------------------------------------------------------------------- #
# sending
# --------------------------------------------------------------------------- #
def test_only_online_config_and_state_are_retained(make, broker):
    bus = make("radar")
    bus.start()
    broker.settle()
    bus.state({"active": True})
    bus.stream({"targets": []})
    bus.command("data", "config-save", {})
    broker.settle()
    assert {topics.kind(m.topic): (m.retain, m.qos) for m in broker.sent} == {
        "online": (True, 1), "state": (True, 1), "stream": (False, 0),
        "command": (False, 1)}


@pytest.mark.parametrize("payload", [None, "on", 5, [1]])
def test_a_message_must_be_an_object(make, payload):
    with pytest.raises(TypeError):
        make("radar").state(payload)


# --------------------------------------------------------------------------- #
# receiving
# --------------------------------------------------------------------------- #
def test_settings_arrive_also_when_they_were_sent_earlier(make, broker):
    broker.publish(topics.config("radar"), {"xOffset": 1})
    broker.settle()
    received = []
    bus = make("radar")
    bus.on_config(received.append)
    bus.start()
    broker.settle()
    broker.publish(topics.config("radar"), {"xOffset": 2})
    broker.settle()
    assert received == [{"xOffset": 1}, {"xOffset": 2}]


def test_topics_of_other_features_with_a_pattern(make, broker):
    received = []
    bus = make("presence")
    bus.on("smartmirror/+/state", lambda topic, payload: received.append((topic, payload)))
    bus.start()
    broker.publish(RADAR_STATE, {"present": True})
    broker.publish(topics.state("camera", "photos"), {"photos": []})
    broker.settle()
    assert received == [(RADAR_STATE, {"present": True})]


@pytest.mark.parametrize("payload", ["", "{", "[]", '"on"', "5", "null"])
def test_a_broken_message_does_not_stop_the_feature(broker, data, payload):
    broker.publish(SAVE, payload)
    broker.publish(SAVE, {"requestId": "a1", "n": 1})
    broker.settle()
    assert data.saved == [{"n": 1}]


def test_a_crash_of_a_handler_does_not_stop_the_feature(make, broker):
    received = []

    def handler(settings):
        received.append(settings)
        raise RuntimeError
    bus = make("radar")
    bus.on_config(handler)
    bus.start()
    for n in (1, 2):
        broker.publish(topics.config("radar"), {"n": n})
    broker.settle()
    assert received == [{"n": 1}, {"n": 2}]


def test_messages_are_handled_in_order_one_after_another(make, broker):
    seen, running = [], []

    def handler(payload):
        assert not running
        running.append(1)
        seen.append(payload["n"])
        running.pop()
    bus = make("radar")
    bus.on_config(handler)
    bus.on_command("active", handler)
    bus.start()
    for n in range(50):
        broker.publish(topics.command("radar", "active") if n % 2
                       else topics.config("radar"), {"n": n})
    broker.settle()
    assert seen == list(range(50))


def test_call_soon_runs_on_the_thread_of_the_handlers(make, broker):
    threads = []

    def note(_settings=None):
        threads.append(threading.current_thread())
        raise RuntimeError      # must not stop the feature either
    bus = make("radar")
    bus.on_config(note)
    bus.start()
    bus.call_soon(note)
    broker.publish(topics.config("radar"), {})
    broker.settle()
    assert len(threads) == 2 and threads[0] is threads[1]
    assert threads[0] is not threading.current_thread()


def test_work_aside_can_return_to_the_thread_of_the_feature(make, broker):
    threads, results = [], []
    bus = make("radar")
    bus.start()

    def here(value):
        threads.append(threading.current_thread())
        if value is None:
            raise BusError("notFound")
        return value

    def aside():
        threads.append(threading.current_thread())
        results.append(bus.call_and_wait(lambda: here(5)))
        with pytest.raises(BusError, match="notFound"):
            bus.call_and_wait(lambda: here(None))
        results.append("end")
    bus.call_soon(here, 1)
    bus.run_aside(aside)
    broker.settle()
    assert results == [5, "end"]
    worker = [t for t in threads if t.name == "bus-radar"]
    assert len(worker) == 3 and len(set(threads)) == 2


def test_call_later_runs_after_some_time_unless_cancelled(make, broker):
    done, finished = [], threading.Event()
    bus = make("radar")
    bus.start()
    bus.call_later(0.01, lambda: done.append("cancelled")).cancel()
    bus.call_later(0.03, lambda: (done.append("ran"), finished.set()))
    assert finished.wait(5) and done == ["ran"]


def test_a_timer_cancelled_too_late_still_does_not_run(make, broker):
    """The time has passed and the function already waits in the queue."""
    done, passed = [], threading.Event()
    bus = make("radar")
    bus.start()

    def busy():
        timer = bus.call_later(0, lambda: done.append(1))
        timer.clock.join(5)      # now it is in the queue behind this function
        timer.cancel()
        passed.set()
    bus.call_soon(busy)
    assert passed.wait(5)
    broker.settle()
    assert done == []


# --------------------------------------------------------------------------- #
# commands and results
# --------------------------------------------------------------------------- #
@pytest.fixture
def answer(make, broker):
    """`answer(handler)` - sends one command and returns all the results."""
    def run(handler, payload=None, **options):
        bus = make("data")
        bus.on_command("config-save", handler, **options)
        bus.start()
        broker.publish(SAVE, {"requestId": "a1", **(payload or {})})
        broker.settle()
        return broker.payloads(SAVED)
    return run


@pytest.mark.parametrize("own_thread", [False, True])
def test_a_command_gets_one_result_with_the_same_request_id(answer, own_thread):
    received = []

    def handler(payload):
        received.append(payload)
        return {"profileId": 2}
    assert answer(handler, {"name": "Eva"}, own_thread=own_thread) == [
        {"requestId": "a1", "status": "done", "profileId": 2}]
    assert received == [{"name": "Eva"}]


def test_a_refused_command_gets_the_code_and_details(answer):
    def refuse(_payload):
        raise BusError("moduleInUse", profileIds=[1])
    assert answer(refuse) == [{"requestId": "a1", "status": "error",
                               "error": "moduleInUse", "profileIds": [1]}]


@pytest.mark.parametrize("handler", [
    lambda _p: 1 / 0, lambda _p: "text", lambda _p: {"n": float("nan")}])
def test_an_unexpected_error_is_failed(answer, handler):
    assert answer(handler) == [{"requestId": "a1", "status": "error", "error": "failed"}]


def test_a_command_without_a_request_id_gets_no_result(broker, data):
    broker.publish(SAVE, {"n": 1})
    broker.settle()
    assert data.saved == [{"n": 1}] and broker.payloads(SAVED) == []


@pytest.mark.parametrize("request_id", [5, "", [1], {"a": 1}])
def test_a_command_with_a_wrong_request_id_is_ignored(broker, data, request_id):
    broker.publish(SAVE, {"requestId": request_id})
    broker.settle()
    assert data.saved == []


def test_an_unknown_command_is_ignored(broker, data):
    broker.publish(topics.command("data", "profile-create"), {"requestId": "a1"})
    broker.settle()
    assert broker.payloads(topics.result("data", "profile-create")) == []


def test_a_retained_command_is_ignored(make, broker):
    broker.publish(SAVE, {"requestId": "a1"}, retain=True)
    broker.settle()
    bus = make("data")
    done = []
    bus.on_command("config-save", done.append)
    bus.start()
    broker.settle()
    assert done == []


def test_after_runs_when_the_result_is_already_sent(make, broker):
    bus = make("data")
    bus.on_command("config-save", lambda _p: {"n": 1},
                   after=lambda payload, result: bus.event(
                       "changed", {"what": payload["what"], **result}))
    bus.start()
    broker.publish(SAVE, {"requestId": "a1", "what": "scenes"})
    broker.settle()
    assert broker.topics()[-2:] == [SAVED, topics.event("data", "changed")]
    assert broker.sent[-1].payload == {"what": "scenes", "n": 1}


def test_after_does_not_run_when_the_command_failed(make, broker):
    def refuse(_payload):
        raise BusError("notFound")
    done = []
    bus = make("data")
    bus.on_command("config-save", refuse, after=lambda *_: done.append(1))
    bus.start()
    broker.publish(SAVE, {"requestId": "a1"})
    broker.settle()
    assert done == []


# --------------------------------------------------------------------------- #
# repeated commands
# --------------------------------------------------------------------------- #
def test_a_repeated_command_is_done_once_and_gets_the_same_result(make, broker):
    done, afterwards = [], []

    def handler(payload):
        done.append(payload)
        return {"n": len(done)}
    bus = make("data")
    bus.on_command("config-save", handler, after=lambda *_: afterwards.append(1))
    bus.start()
    for _ in range(3):
        broker.publish(SAVE, {"requestId": "a1"})
    broker.settle()
    assert len(done) == len(afterwards) == 1
    assert broker.payloads(SAVED) == [{"requestId": "a1", "status": "done", "n": 1}] * 3


def test_a_command_repeated_while_running_gets_one_result(make, broker):
    started, finish, done = threading.Event(), threading.Event(), []

    def slow(_payload):
        started.set()
        finish.wait(5)
        done.append(1)
    bus = make("data")
    bus.on_command("config-save", slow, own_thread=True)
    # Handled after the repeated one, so by then that was already decided.
    bus.on_command("config-reset", lambda _p: finish.set())
    bus.start()
    broker.publish(SAVE, {"requestId": "a1"})
    assert started.wait(5)
    broker.publish(SAVE, {"requestId": "a1"})
    broker.publish(topics.command("data", "config-reset"), {})
    broker.settle()
    assert done == [1] and len(broker.payloads(SAVED)) == 1


def test_only_the_last_results_are_remembered(broker, data):
    for n in range(REMEMBERED_RESULTS + 1):
        broker.publish(SAVE, {"requestId": f"r{n}"})
    broker.publish(SAVE, {"requestId": f"r{REMEMBERED_RESULTS}"})   # remembered
    broker.publish(SAVE, {"requestId": "r0"})                       # forgotten
    broker.settle()
    assert len(data.saved) == REMEMBERED_RESULTS + 2


def test_a_large_result_is_not_kept_in_memory(answer, make, broker):
    done = []

    def photo(_payload):
        done.append(1)
        return {"data": "x" * REMEMBERED_RESULT_SIZE}
    answer(photo)
    broker.publish(SAVE, {"requestId": "a1"})
    broker.settle()
    assert len(done) == 2


# --------------------------------------------------------------------------- #
# asking another feature
# --------------------------------------------------------------------------- #
@pytest.fixture
def radar(make, broker):
    bus = make("radar")
    bus.uses("data", "config-save")
    bus.start()
    broker.settle()
    return bus


def test_a_request_returns_the_result(make, broker, radar):
    data = make("data")
    data.on_command("config-save", lambda p: {"got": p})
    data.start()
    broker.settle()
    assert radar.request("data", "config-save", {"n": 1}) == {"got": {"n": 1}}


def test_a_refused_request_raises_the_code(make, broker, radar):
    def refuse(_payload):
        raise BusError("moduleInUse", profileIds=[1])
    data = make("data")
    data.on_command("config-save", refuse)
    data.start()
    broker.settle()
    with pytest.raises(BusError) as error:
        radar.request("data", "config-save", {})
    assert (error.value.code, error.value.details) == ("moduleInUse", {"profileIds": [1]})


def test_a_request_without_an_answer_ends_with_timeout(radar, broker):
    with pytest.raises(BusError, match="timeout"):
        radar.request("data", "config-save", {}, timeout=0.05)
    broker.publish(SAVED, {"requestId": "nobody", "status": "done"})
    broker.publish(SAVED, {"requestId": [1], "status": "done"})
    broker.settle()


def test_a_request_without_a_broker_ends_at_once(radar, broker):
    broker.shut_down()
    broker.settle()
    with pytest.raises(BusError, match="offline"):
        radar.request("data", "config-save", {})
    broker.start_again()
    broker.settle()
    assert broker.payloads(SAVE) == []     # nothing was queued


def test_a_handler_can_ask_another_feature(make, broker, data):
    """The result comes while the only thread of the feature is waiting."""
    radar = make("radar")
    radar.uses("data", "config-save")
    radar.on_command("calibrate",
                     lambda _p: radar.request("data", "config-save", {"xOffset": 1}))
    radar.start()
    broker.publish(topics.command("radar", "calibrate"), {"requestId": "a1"})
    broker.settle()
    assert data.saved == [{"xOffset": 1}]
    assert broker.payloads(topics.result("radar", "calibrate")) == [
        {"requestId": "a1", "status": "done"}]


def test_a_command_on_its_own_thread_does_not_block_the_others(make, broker):
    finish, done = threading.Event(), []
    bus = make("camera")
    bus.on_command("photo-put", lambda _p: finish.wait(5) and None, own_thread=True)
    bus.on_command("mode", lambda _p: (done.append(1), finish.set()) and None)
    bus.start()
    broker.publish(topics.command("camera", "photo-put"), {"requestId": "a1"})
    broker.publish(topics.command("camera", "mode"), {})
    broker.settle()
    assert done == [1]


# --------------------------------------------------------------------------- #
# mistakes in the code are found at once
# --------------------------------------------------------------------------- #
def test_mistakes_in_a_feature_are_errors(make):
    with pytest.raises(ValueError):
        make("toaster")
    bus = make("presence")
    with pytest.raises(ValueError):
        bus.on_config(print)             # presence has no settings
    with pytest.raises(ValueError):
        bus.on_command("nonsense", print)
    with pytest.raises(RuntimeError):
        bus.request("data", "config-save", {})   # without uses()
    bus.start()
    with pytest.raises(RuntimeError):
        bus.on(RADAR_STATE, print)       # too late, already subscribed


def test_subscriptions_match_what_was_registered(make):
    bus = make("radar")
    bus.on_config(print)
    bus.on_command("active", print)
    bus.on_command("stream", print)
    bus.uses("data", "config-save")
    assert bus.subscriptions() == {
        "smartmirror/radar/config/set", "smartmirror/radar/command/+", SAVED}


def test_the_log_never_contains_a_payload(answer, broker, caplog):
    def crash(payload):
        raise ValueError(payload["password"])
    with caplog.at_level(logging.DEBUG):
        answer(crash, {"password": "secret"})
        broker.publish(SAVE, '{"password": "secret"')
        broker.publish(SAVE, {"requestId": 5, "password": "secret"})
        broker.settle()
    assert "ValueError" in caplog.text and "a1" in caplog.text
    assert "secret" not in caplog.text


# --------------------------------------------------------------------------- #
# the real connection, without a broker
# --------------------------------------------------------------------------- #
class FakePaho:
    def __init__(self):
        self.calls = []

    def subscribe(self, patterns):
        self.calls.append(("subscribe", patterns))
        return 0, 7

    def publish(self, topic, _text, qos, retain):
        self.calls.append(("publish", topic))


@pytest.fixture
def real(monkeypatch):
    bus = Bus("radar")
    bus.on_config(print)
    bus._connection._patterns = sorted(bus.subscriptions())
    paho = FakePaho()
    monkeypatch.setattr(bus._connection, "_client", paho)
    return bus, bus._connection, paho


def test_nothing_is_sent_before_the_subscription_is_confirmed(real):
    """paho sends old unconfirmed messages again right after on_connect. A
    state sent from there would be overwritten by an old one."""
    bus, connection, paho = real
    bus.state({"present": False})
    connection._on_connect(paho, None, {}, 0)
    assert paho.calls == [("subscribe", [("smartmirror/radar/config/set", 1)])]
    connection._on_subscribe(paho, None, 99, (1,))      # somebody else's
    assert len(paho.calls) == 1
    connection._on_subscribe(paho, None, 7, (1,))
    assert paho.calls[1:] == [("publish", RADAR_ONLINE), ("publish", RADAR_STATE)]


def test_a_refused_connection_is_not_ready(real):
    bus, connection, paho = real
    connection._on_connect(paho, None, {}, 5)
    assert paho.calls == [] and not bus._ready


def test_the_password_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("MQTT_USERNAME", "mirror")
    monkeypatch.setenv("MQTT_PASSWORD", "secret")
    client = Bus("radar")._connection._client
    assert (client._username, client._password) == (b"mirror", b"secret")
    assert (client._will_topic, client._will_payload, client._will_retain) == (
        RADAR_ONLINE.encode(), b'{"online": false}', True)
