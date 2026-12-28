"""Reading the camera, recognizing and the live picture, without a camera and
without the libraries."""

import http.client
import pickle
import threading
import time

import pytest

from features.camera import driver
from features.camera.capture import Capture
from features.camera.constants import (
    DEFAULTS, FACE, GESTURE, IDLE, LEARN, STEADY_FINGERS,
)
from features.camera.gestures import SteadyCount
from features.camera.http import make_server
from features.camera.picture import Picture
from features.camera.recognition import Face, FaceRecognizer
from features.data import defaults

FAST = {**DEFAULTS, "framerate": 1000}


def test_the_defaults_are_the_same_as_in_data():
    assert DEFAULTS == defaults.values("camera")


class Camera:
    uses_rotation = False
    opened, broken = [], False

    def __init__(self, width, height):
        if Camera.broken:
            raise OSError("busy")
        Camera.opened.append((width, height))
        self.applied, self.closed = [], False
        Camera.last = self

    def read(self):
        if Camera.broken:
            raise OSError("unplugged")
        return "frame"

    def apply(self, settings):
        self.applied.append(settings)

    def close(self):
        self.closed = True


class Faces:
    found, tolerances = [], []

    def prepare(self):
        pass

    def find(self, _frame, tolerance):
        self.tolerances.append(tolerance)
        return self.found


class Hands:
    fingers = 0

    def prepare(self):
        raise ImportError("no mediapipe here")

    def count(self, _frame):
        return self.fingers


def until(condition):
    end = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < end
        time.sleep(0.002)


@pytest.fixture
def make(monkeypatch):
    monkeypatch.setattr("features.camera.capture.REOPEN_WAIT_S", 0.01)
    Camera.opened, Camera.broken = [], False
    captures = []

    def create(**options):
        capture = Capture(Camera, Faces(), Hands(), Picture(), **options)
        capture.faces, capture.fingers = [], []
        capture.on_face, capture.on_fingers = capture.faces.append, capture.fingers.append
        capture.set_settings(FAST)
        capture.start()
        captures.append(capture)
        return capture
    yield create
    for capture in captures:
        capture.stop()


def test_faces_are_searched_only_when_asked(make):
    capture = make()
    until(lambda: capture.is_open)
    time.sleep(0.03)
    assert capture.faces == []
    capture._faces.found = [Face((1, 2, 3, 4), None), Face((5, 6, 7, 8), 2)]
    capture.set_mode(FACE)
    until(lambda: 2 in capture.faces)
    capture.set_mode(IDLE)
    time.sleep(0.03)
    count = len(capture.faces)
    time.sleep(0.03)
    assert len(capture.faces) == count


def test_fingers_are_counted_when_steady(make):
    capture = make()
    capture.set_mode(GESTURE)
    capture._hands.fingers = 2
    until(lambda: capture.fingers == [2])
    capture._hands.fingers = 0
    until(lambda: capture.fingers == [2, 0])


def test_settings_are_used_at_once_and_a_new_size_opens_the_camera_again(make):
    capture = make()
    until(lambda: Camera.opened)
    capture.set_settings({**FAST, "contrast": 2.0, "recognitionTolerance": 0.3})
    capture.set_mode(LEARN)
    until(lambda: Camera.last.applied and Camera.last.applied[-1]["contrast"] == 2.0)
    until(lambda: capture._faces.tolerances and capture._faces.tolerances[-1] == 0.3)
    first = Camera.last
    capture.set_settings({**FAST, "resolutionWidth": 1280, "resolutionHeight": 720})
    until(lambda: Camera.opened == [(640, 480), (1280, 720)])
    assert first.closed


def test_a_size_the_camera_does_not_have_is_not_used(make):
    capture = make()
    until(lambda: Camera.opened)
    capture.set_settings({**FAST, "resolutionWidth": 123})
    time.sleep(0.03)
    assert Camera.opened == [(640, 480)]


def test_a_failed_camera_is_opened_again(make):
    capture = make()
    until(lambda: capture.is_open)
    Camera.broken = True
    until(lambda: not capture.is_open)
    Camera.broken = False
    until(lambda: capture.is_open)


def test_a_webcam_is_open_only_when_it_is_needed(make):
    capture = make(keep_open=False)
    time.sleep(0.05)
    assert Camera.opened == []
    capture.set_mode(FACE)
    until(lambda: capture.is_open)
    capture.set_mode(IDLE)
    until(lambda: not capture.is_open)
    assert Camera.last.closed


def test_a_photo_can_be_taken_also_with_a_closed_webcam(make, monkeypatch):
    monkeypatch.setattr(Camera, "read", lambda _self: ["frame"])
    monkeypatch.setattr("features.camera.capture.PHOTO_TIMEOUT_S", 0.1)
    capture = make(keep_open=False)
    assert capture.take_photo() == ["frame"]
    until(lambda: not capture.is_open)
    Camera.broken = True
    monkeypatch.setattr(Camera, "read", lambda _self: 1 / 0)
    assert capture.take_photo() is None


def test_steady_fingers():
    steady = SteadyCount()
    # A hand goes up to three, stays, and goes down again.
    counts = [0, 1, 2, 3, 3, 3, 3, 2, 3, 3, 3, 1, 0, 0, 0]
    assert [c for c in map(steady.update, counts) if c is not None] == [3, 0]
    assert STEADY_FINGERS == 3


# --------------------------------------------------------------------------- #
# recognition
# --------------------------------------------------------------------------- #
class Library:
    """Encodings are single numbers here."""

    @staticmethod
    def face_locations(frame, **_):
        return [(0, 0, 0, i) for i in range(len(frame))]

    @staticmethod
    def face_encodings(frame, _boxes):
        return frame

    @staticmethod
    def face_distance(known, encoding):
        return [abs(k - encoding) for k in known]


@pytest.fixture
def recognizer(tmp_path):
    path = tmp_path / "faces.pickle"

    def learn(content):
        path.write_bytes(content if isinstance(content, bytes) else pickle.dumps(content))
        import os
        learn.time = getattr(learn, "time", 0) + 1
        os.utime(path, ns=(learn.time, learn.time))
    r = FaceRecognizer(str(path))
    r._library = Library
    r.learn = learn
    return r


def ids(recognizer, *faces, tolerance=0.5):
    return [f.profile_id for f in recognizer.find(list(faces), tolerance)]


def test_the_most_similar_face_wins(recognizer):
    recognizer.learn({"encodings": [1.0, 1.4], "profileIds": [2, 3]})
    assert ids(recognizer, 1.3, 1.1, 5.0) == [3, 2, None]
    assert ids(recognizer, 1.3, tolerance=0.05) == [None]


def test_newly_learned_faces_are_known_at_once(recognizer):
    assert ids(recognizer, 1.0) == [None]
    recognizer.learn({"encodings": [1.0], "profileIds": [2]})
    assert ids(recognizer, 1.0) == [2]


@pytest.mark.parametrize("content", [
    b"", b"nonsense", {"encodings": [1.0], "names": ["somebody"]}, []])
def test_unusable_face_data_mean_nobody_is_known(recognizer, content):
    recognizer.learn(content)
    assert ids(recognizer, 1.0) == [None]


# --------------------------------------------------------------------------- #
# settings of the picture
# --------------------------------------------------------------------------- #
def test_settings_become_controls_the_camera_has():
    available = {"Brightness", "AeEnable", "ExposureTime", "AnalogueGain"}
    assert driver.controls_from(DEFAULTS, available) == {"Brightness": 0.0, "AeEnable": True}
    manual = {**DEFAULTS, "exposureTimeUs": 8000, "analogueGain": 0.2, "awbMode": "Nonsense"}
    assert driver.controls_from(manual, available | {"AwbMode"}) == {
        "Brightness": 0.0, "AeEnable": True, "ExposureTime": 8000, "AnalogueGain": 1.0}


# --------------------------------------------------------------------------- #
# live picture
# --------------------------------------------------------------------------- #
@pytest.fixture
def stream():
    picture = Picture()
    server = make_server("127.0.0.1", 0, picture)
    threading.Thread(target=server.serve_forever, args=[0.01], daemon=True).start()
    yield picture, server.server_address[1]
    server.shutdown()
    server.server_close()


def test_the_live_picture(stream):
    picture, port = stream
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    connection.request("GET", "/stream.mjpg")
    response = connection.getresponse()
    until(lambda: picture.is_watched)
    picture.write(b"JPEG1")
    assert response.read(61).endswith(b"Content-Length: 5\r\n\r\nJPEG1")
    connection.close()
    response.close()

    def closed():
        picture.write(b"x" * 100000)
        return not picture.is_watched
    until(closed)


def test_nothing_else_is_served(stream):
    connection = http.client.HTTPConnection("127.0.0.1", stream[1], timeout=5)
    connection.request("GET", "/photo?name=x")
    assert connection.getresponse().status == 404
    connection.close()
