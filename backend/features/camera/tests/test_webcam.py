"""Which camera of a Mac is used."""

import json
import subprocess

import pytest

from features.camera.fake_driver import webcam_index


def camera(name, unique_id):
    return {"_name": name, "spcamera_model-id": name, "spcamera_unique-id": unique_id}


BUILT_IN = camera("HD kamera FaceTime", "FDF9")
IPHONE = camera("Kamera zařízení Domesko’s iPhone", "3A11")
DESK_VIEW = camera("Kamera Pohled na stůl zařízení iPhone", "0B22")
USB = camera("USB Camera", "0x14")


@pytest.fixture
def cameras(monkeypatch):
    monkeypatch.delenv("MIRROR_WEBCAM_INDEX", raising=False)

    def set_(*found, output=None):
        text = output if output is not None else json.dumps({"SPCameraDataType": list(found)})
        monkeypatch.setattr("features.camera.fake_driver.subprocess.run", lambda c, **_:
                            subprocess.CompletedProcess(c, 0, text, ""))
    return set_


@pytest.mark.parametrize("found,index", [
    ([BUILT_IN], 0),
    ([BUILT_IN, IPHONE], 1),                    # OpenCV has the iPhone first
    ([BUILT_IN, IPHONE, DESK_VIEW], 2),
    ([USB, BUILT_IN, IPHONE], 2),
    ([IPHONE, USB], 0),                         # no built in one
    ([IPHONE], 0),
    ([], 0)])
def test_the_camera_of_the_computer_is_used_not_the_phone(cameras, found, index):
    cameras(*found)
    assert webcam_index() == index


def test_another_camera_can_be_chosen(cameras, monkeypatch):
    cameras(BUILT_IN, IPHONE)
    monkeypatch.setenv("MIRROR_WEBCAM_INDEX", "0")
    assert webcam_index() == 0


def test_without_a_list_of_cameras_the_first_one_is_used(cameras):
    cameras(output="")
    assert webcam_index() == 0
