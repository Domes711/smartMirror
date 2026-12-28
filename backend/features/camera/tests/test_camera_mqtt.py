"""Messages of the camera, compared with the workflows. The capture is only
pretended: it says what it is told to see."""

import time

import pytest

from features.camera.constants import FACE, GESTURE, LEARN
from features.camera.mqtt import CameraMqtt
from shared import topics
from shared.bus import Bus
from shared.tests.fake_broker import FakeBroker
from shared.tests.workflows import replay

STATE, MODE = topics.state("camera"), topics.command("camera", "mode")
RECOGNITION = topics.event("camera", "recognition")


class FakeCapture:
    is_open = True
    fps = 15.2

    def __init__(self):
        self.sees = None
        self.settings = None
        self.mode = "idle"

    def set_mode(self, mode):
        self.mode = mode
        if mode in (FACE, LEARN) and self.sees:
            self.on_face(self.sees)

    def set_settings(self, settings):
        self.settings = settings

    def start(self):
        pass

    def stop(self):
        pass


@pytest.fixture
def broker():
    return FakeBroker()


@pytest.fixture
def camera(broker, monkeypatch):
    """Not started. Its time runs 100 times faster."""
    monkeypatch.setenv("MIRROR_FAKE_HARDWARE", "1")
    bus = Bus("camera", connection=broker.connection)
    call_later = bus.call_later
    monkeypatch.setattr(bus, "call_later", lambda s, f: call_later(s / 100, f))
    feature = CameraMqtt(bus, FakeCapture())
    feature.capture = feature._capture
    yield feature
    feature.stop()


@pytest.fixture
def running(camera, broker):
    camera.start()
    broker.settle()
    return camera


def wait_for_mode(broker, mode, times=1):
    end = time.monotonic() + 5
    while [p["mode"] for p in broker.payloads(STATE)].count(mode) < times:
        assert time.monotonic() < end, broker.payloads(STATE)
        time.sleep(0.005)
    broker.settle()


@pytest.fixture
def unknown_person(running, broker):
    """Somebody the camera does not know, so it watches fingers."""
    broker.publish(topics.state("presence"), {"present": True})
    wait_for_mode(broker, GESTURE)
    return running


# --------------------------------------------------------------------------- #
# workflows
# --------------------------------------------------------------------------- #
def test_workflow_boot(camera, broker):
    """All but state/photos, that comes in step 14."""
    camera.start()
    broker.settle()
    assert [(m.topic, m.payload) for m in broker.sent] == [
        (topics.online("camera"), {"online": True}),
        (STATE, {"mode": "idle", "cameraOpen": True, "presenceDriven": True, "fps": 15,
                 "detectedProfileId": None, "fingerCount": None})]


def test_workflow_known_person(running, broker):
    running.capture.sees = 2
    replay(broker, "arrive", "known person", feature="camera")


def test_workflow_unknown_person(running, broker):
    replay(broker, "arrive", "unknown person", feature="camera")


def test_workflow_leave(running, broker):
    broker.publish(topics.state("presence"), {"present": True})
    broker.settle()
    replay(broker, "leave", "left", feature="camera")


def test_coming_right_back_starts_a_new_search(running, broker):
    for present in (True, False, True):
        broker.publish(topics.state("presence"), {"present": present})
    broker.settle()
    assert [p["mode"] for p in broker.payloads(STATE)][:4] == ["idle", "face", "idle", "face"]


def test_workflow_gesture_recognized(unknown_person, broker):
    unknown_person.capture.sees = 2
    replay(broker, "gesture", "recognized", feature="camera",
           start=lambda: unknown_person.capture.on_fingers(2))


def test_workflow_gesture_not_recognized(unknown_person, broker):
    replay(broker, "gesture", "not recognized again", feature="camera",
           start=lambda: unknown_person.capture.on_fingers(2))


def test_workflow_gesture_other_number(unknown_person, broker):
    replay(broker, "gesture", "other number of fingers", feature="camera",
           start=lambda: unknown_person.capture.on_fingers(3))


def test_workflow_dev_mode(running, broker):
    running.capture.sees = 2
    replay(broker, "camdev", feature="camera")


# --------------------------------------------------------------------------- #
# beyond the workflows
# --------------------------------------------------------------------------- #
def test_dev_mode_ends_without_a_renewal(running, broker):
    broker.publish(MODE, {"mode": "learn"})
    wait_for_mode(broker, LEARN)
    wait_for_mode(broker, "idle", times=2)
    assert broker.payloads(STATE)[-1]["presenceDriven"] is True


def test_a_renewal_keeps_dev_mode_on(running, broker, monkeypatch):
    timers = []

    class Timer:
        def cancel(self):
            timers.remove(self)
    monkeypatch.setattr(running.camera, "_call_later",
                        lambda _s, _f: timers.append(Timer()) or timers[-1])
    for _ in range(3):
        broker.publish(MODE, {"mode": "learn"})
    broker.settle()
    assert len(timers) == 1
    assert [p["mode"] for p in broker.payloads(STATE)].count("learn") == 1


def test_in_dev_mode_nobody_is_only_in_the_state(running, broker):
    """An event with null would show the default profile on the mirror."""
    broker.publish(MODE, {"mode": "learn"})
    broker.settle()
    for seen in (2, 2, None, 3):
        running.capture.on_face(seen)
    broker.settle()
    assert broker.payloads(RECOGNITION) == [{"profileId": 2}, {"profileId": 3}]
    assert [p["detectedProfileId"] for p in broker.payloads(STATE)[-4:]] == [None, 2, None, 3]


def test_fingers_in_dev_mode_start_nothing(running, broker):
    broker.publish(MODE, {"mode": "gesture"})
    broker.settle()
    for count in (2, 0):
        running.capture.on_fingers(count)
    broker.settle()
    assert broker.payloads(topics.event("camera", "gesture")) == [{"fingers": 2}]
    assert [p["fingerCount"] for p in broker.payloads(STATE)[-2:]] == [2, None]


@pytest.mark.parametrize("mode", ["face", "idle", "dance", 5, ""])
def test_a_wrong_dev_mode_is_refused(running, broker, mode):
    broker.publish(MODE, {"requestId": "a1", "mode": mode})
    broker.settle()
    assert broker.payloads(topics.result("camera", "mode"))[0]["error"] == "invalidInput"


def test_settings_are_passed_on_also_after_a_start(camera, broker):
    broker.publish(topics.config("camera"), {"recognitionTolerance": 0.4})
    camera.start()
    broker.settle()
    assert camera.capture.settings == {"recognitionTolerance": 0.4}


def test_a_camera_that_opens_later_is_reported(running, broker):
    running.capture.is_open = False
    running.capture.on_open()
    broker.settle()
    assert broker.payloads(STATE)[-1]["cameraOpen"] is False


def test_pretended_fingers(unknown_person, broker):
    broker.publish(topics.command("camera", "pretend"), {"fingers": 2})
    wait_for_mode(broker, FACE, times=2)
    assert broker.payloads(topics.event("camera", "gesture")) == [{"fingers": 2}]
