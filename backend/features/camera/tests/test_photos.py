"""Photos on the disk, learning faces and the move from the old version. The
libraries for pictures are not needed, a picture is any text with JPEG in it."""

import base64
import json
import os
import subprocess
import threading

import pytest

from features.camera import photos as photos_module
from features.camera import training
from features.camera.mqtt import CameraMqtt
from features.camera.photos import Photos
from features.camera.recognition import load_faces, save_faces
from features.camera.tools import convert_photos
from shared import topics
from shared.bus import Bus
from shared.tests.fake_broker import FakeBroker
from shared.tests.workflows import replay

PHOTOS, TRAINING = topics.state("camera", "photos"), topics.state("camera", "training")


def upload(data):
    return data if b"JPEG" in data else None


@pytest.fixture(autouse=True)
def no_libraries(monkeypatch):
    monkeypatch.setattr(photos_module, "jpeg_from_upload", upload)
    monkeypatch.setattr(photos_module, "jpeg_from_frame", lambda frame: b"JPEG " + frame)
    monkeypatch.setattr(convert_photos, "jpeg_from_upload", upload)


@pytest.fixture
def folder(tmp_path):
    return tmp_path / "dataset"


@pytest.fixture
def photos(folder):
    return Photos(str(folder))


def put(folder, name, content=b"JPEG", time=1000):
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    os.utime(path, (time, time))


# --------------------------------------------------------------------------- #
# on the disk
# --------------------------------------------------------------------------- #
def test_the_list_is_read_from_the_disk(photos, folder):
    assert photos.all() == []
    put(folder, "2/bbb.jpg", time=2000)
    put(folder, "10/aaa.jpg", time=1000)
    assert photos.all() == [
        {"photoId": "aaa", "profileId": 10, "createdAt": "1970-01-01T00:16:40Z"},
        {"photoId": "bbb", "profileId": 2, "createdAt": "1970-01-01T00:33:20Z"}]


def test_what_is_not_a_photo_of_the_new_version_is_left_alone(photos, folder):
    for name in ("somebody/1.jpg", "2/note.txt", "2/With Name.jpg", "2/.hidden.jpg"):
        put(folder, name)
    put(folder, "file")
    assert photos.all() == []


def test_adding_reading_and_deleting(photos):
    first, second = photos.add(2, b"JPEG 1"), photos.add(2, b"JPEG 2")
    assert first != second and photos.read(first) == b"JPEG 1"
    assert photos.delete(first) and not photos.delete(first)
    assert photos.read(first) is None
    assert [p["photoId"] for p in photos.all()] == [second]


@pytest.mark.parametrize("photo_id", [
    "../2/aaa", "..", "", "aaa.jpg", "a/b", "*", None, 5, ["aaa"], "AAA"])
def test_a_photo_id_cannot_lead_anywhere_else(photos, folder, photo_id):
    put(folder, "2/aaa.jpg")
    put(folder, "secret.jpg")
    assert photos.read(photo_id) is None and not photos.delete(photo_id)


def test_deleting_everything_of_one_profile(photos):
    photos.add(2, b"JPEG")
    kept = photos.add(3, b"JPEG")
    photos.delete_all(2)
    photos.delete_all(99)
    assert [p["photoId"] for p in photos.all()] == [kept]
    assert not os.path.exists(photos.folder_of(2))


# --------------------------------------------------------------------------- #
# face data
# --------------------------------------------------------------------------- #
def test_learning_one_profile_keeps_the_others(tmp_path):
    path = str(tmp_path / "var" / "faces")
    training.replace_faces(path, 2, [1.0, 2.0])
    training.replace_faces(path, 3, [3.0])
    training.replace_faces(path, 2, [4.0])
    assert load_faces(path) == ([3.0, 4.0], [3, 2])
    training.replace_faces(path, 2, [])
    assert load_faces(path) == ([3.0], [3])
    assert os.listdir(tmp_path / "var") == ["faces"]


@pytest.mark.parametrize("outcome", [
    lambda c, **_: subprocess.CompletedProcess(c, 1, "", "Traceback: no library"),
    lambda c, **_: (_ for _ in ()).throw(subprocess.TimeoutExpired(c, 600))])
def test_a_failed_training_is_an_error(monkeypatch, outcome):
    monkeypatch.setattr(training.subprocess, "run", outcome)
    with pytest.raises(OSError):
        training.learn("folder")


# --------------------------------------------------------------------------- #
# messages
# --------------------------------------------------------------------------- #
class Capture:
    is_open, fps, frame = True, 15, b"frame"
    set_mode = set_settings = start = stop = lambda *_: None

    def take_photo(self):
        return self.frame


@pytest.fixture
def broker():
    return FakeBroker()


@pytest.fixture
def camera(broker, photos, tmp_path):
    feature = CameraMqtt(Bus("camera", connection=broker.connection), Capture(), photos,
                         str(tmp_path / "faces"))
    feature.faces = str(tmp_path / "faces")
    yield feature
    feature.stop()


@pytest.fixture
def running(camera, broker, folder):
    """With the photo k3f9x2 of profile 2, as in the workflows."""
    put(folder, "2/k3f9x2.jpg", b"JPEG k3f9x2")
    camera.start()
    broker.settle()
    return camera


@pytest.fixture
def ask(running, broker):
    def send(command, payload):
        broker.sent.clear()
        broker.publish(topics.command("camera", command),
                       {"requestId": os.urandom(4).hex(), **payload})
        broker.settle()
        [result] = broker.payloads(topics.result("camera", command))
        return result
    return send


def test_workflow_boot(camera, broker, folder):
    put(folder, "2/k3f9x2.jpg")
    replay(broker, "boot", feature="camera", start=camera.start)


def test_workflow_photo_with_the_mirror(running, broker):
    replay(broker, "photo", "with the mirror camera", feature="camera")


def test_workflow_view(running, broker):
    replay(broker, "photos", "view", feature="camera")
    result = broker.payloads(topics.result("camera", "photo-get"))[0]
    assert base64.b64decode(result["data"]) == b"JPEG k3f9x2"


def test_workflow_delete(running, broker):
    replay(broker, "photos", "delete", feature="camera")


def test_workflow_delete_a_profile(running, broker):
    save_faces(running.faces, [1.0, 2.0], [2, 3])
    replay(broker, "pdelete", "success", feature="camera")
    assert load_faces(running.faces) == ([2.0], [3])


def test_workflow_training(running, broker, monkeypatch):
    monkeypatch.setattr(training, "learn", lambda _folder: [1.0])
    replay(broker, "train", "success", feature="camera")
    assert load_faces(running.faces) == ([1.0], [2])


@pytest.mark.parametrize("profile_id,learn,error", [
    (2, lambda _folder: [], "noFace"),
    (99, None, "noFace"),               # no photos at all
    (2, lambda _folder: (_ for _ in ()).throw(OSError("x")), "failed")])
def test_a_training_without_a_face(running, broker, monkeypatch, profile_id, learn, error):
    monkeypatch.setattr(training, "learn", learn)
    broker.publish(topics.command("camera", "train"), {"profileId": profile_id})
    broker.settle()
    assert broker.payloads(TRAINING) == [
        {"status": "running"}, {"status": "error", "error": error}]


def test_a_photo_from_a_phone(ask, broker, photos):
    result = ask("photo-put", {"profileId": 3, "data": base64.b64encode(b"JPEG new").decode()})
    assert photos.read(result["photoId"]) == b"JPEG new"
    # The answer first, then the new list.
    assert [m.topic for m in broker.sent][1:] == [topics.result("camera", "photo-put"), PHOTOS]
    assert [p["profileId"] for p in broker.payloads(PHOTOS)[0]["photos"]] == [2, 3]


@pytest.mark.parametrize("command,payload,error", [
    ("photo-put", {"profileId": 2, "data": "not base64!"}, "invalidInput"),
    ("photo-put", {"profileId": 2, "data": ""}, "invalidInput"),
    ("photo-put", {"profileId": 2}, "invalidInput"),
    ("photo-put", {"profileId": 2, "data": base64.b64encode(b"text").decode()}, "invalidInput"),
    ("photo-put", {"profileId": "../x", "data": "SlBFRw=="}, "invalidInput"),
    ("photo-put", {"profileId": True, "data": "SlBFRw=="}, "invalidInput"),
    ("photo-capture", {}, "invalidInput"),
    ("photo-get", {"photoId": "../../etc/passwd"}, "notFound"),
    ("photo-delete", {}, "notFound"),
    ("photos-delete", {"profileId": 0}, "invalidInput"),
    ("train", {"profileId": None}, "invalidInput")])
def test_wrong_commands_are_refused(ask, photos, command, payload, error):
    assert ask(command, payload)["error"] == error
    assert len(photos.all()) == 1


def test_a_camera_that_does_not_work_takes_no_photo(ask, running, photos):
    running._capture.frame = None
    assert ask("photo-capture", {"profileId": 2})["error"] == "cameraOffline"
    assert len(photos.all()) == 1


def test_a_profile_deleted_during_training_does_not_come_back(running, broker, monkeypatch):
    started, finish = threading.Event(), threading.Event()

    def learn(_folder):
        started.set()
        finish.wait(5)
        return [1.0]
    monkeypatch.setattr(training, "learn", learn)
    broker.publish(topics.command("camera", "train"), {"profileId": 2})
    assert started.wait(5)
    broker.publish(topics.command("camera", "photos-delete"), {"profileId": 2})
    broker.publish(topics.command("camera", "photo-delete"), {"photoId": "x"})
    finish.set()
    broker.settle()
    assert load_faces(running.faces) == ([], [])


def test_trainings_run_one_after_another(running, broker, folder, monkeypatch):
    put(folder, "3/aaa.jpg")
    running_now, order = [], []

    def learn(photos_folder):
        assert not running_now
        running_now.append(1)
        order.append(os.path.basename(photos_folder))
        running_now.pop()
        return [1.0]
    monkeypatch.setattr(training, "learn", learn)
    for profile_id in (2, 3, 3):
        broker.publish(topics.command("camera", "train"), {"profileId": profile_id})
    broker.settle()
    assert order[:2] == ["2", "3"]
    assert load_faces(running.faces)[1] == [2, 3]


# --------------------------------------------------------------------------- #
# the move from the old version
# --------------------------------------------------------------------------- #
@pytest.fixture
def old(tmp_path):
    old = tmp_path / "old"
    put(old, "domesek/1.jpg", b"JPEG 1", time=1000)
    put(old, "domesek/2.png", b"JPEG 2", time=2000)
    put(old, "domesek/broken.jpg", b"text")
    put(old, "domesek/notes.txt", b"JPEG")
    put(old, "eva/1.jpg", b"JPEG 3", time=3000)
    return old


def snapshot(folder):
    return {str(p.relative_to(folder)): (p.read_bytes(), p.stat().st_mtime_ns)
            for p in folder.rglob("*") if p.is_file()}


def test_old_photos_are_copied_and_the_originals_stay(old, photos, folder):
    before = snapshot(old)
    assert convert_photos.convert(str(old), str(folder), {"domesek": 2, "eva": 3}) == {
        "domesek": 2, "eva": 1}
    assert snapshot(old) == before
    assert [(p["profileId"], p["createdAt"]) for p in photos.all()] == [
        (2, "1970-01-01T00:16:40Z"), (2, "1970-01-01T00:33:20Z"), (3, "1970-01-01T00:50:00Z")]
    assert "domesek" not in json.dumps(photos.all()) + str(list(folder.rglob("*")))


def test_the_new_photos_can_be_next_to_the_old_ones(old):
    before = snapshot(old)
    convert_photos.convert(str(old), str(old), {"domesek": 2, "eva": 3})
    assert before.items() <= snapshot(old).items()
    with pytest.raises(ValueError, match="already"):
        convert_photos.convert(str(old), str(old), {"domesek": 2, "eva": 3})


@pytest.mark.parametrize("numbers,problem", [
    ({"domesek": 2}, "eva"), ({"domesek": 2, "eva": 3, "adam": 4}, "adam")])
def test_a_missing_person_stops_it_before_anything_is_written(old, folder, numbers, problem):
    with pytest.raises(ValueError, match=problem):
        convert_photos.convert(str(old), str(folder), numbers)
    assert not folder.exists()
