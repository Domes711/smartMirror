"""What the camera does and when."""

import pytest

from features.camera.constants import FACE, GESTURE, IDLE, LEARN
from features.camera.mode_controller import CameraModeController


@pytest.fixture
def c():
    return CameraModeController()


@pytest.fixture
def in_gesture(c):
    c.set_present(True)
    c.face_window_over()
    return c


def test_somebody_starts_the_search_and_a_known_face_ends_it(c):
    assert c.set_present(True) and c.mode == FACE
    assert not c.set_present(True)
    assert c.face_found() and c.mode == IDLE


def test_nobody_known_means_watching_fingers(c):
    c.set_present(True)
    assert c.face_window_over() and c.mode == GESTURE


@pytest.mark.parametrize("before", [lambda c: None, lambda c: c.face_window_over()])
def test_leaving_ends_everything(c, before):
    c.set_present(True)
    before(c)
    assert c.set_present(False) and c.mode == IDLE


def test_late_results_do_not_matter(c):
    c.set_present(True)
    c.set_present(False)
    assert not c.face_found() and not c.face_window_over() and c.mode == IDLE


def test_two_fingers_search_again(in_gesture):
    assert in_gesture.fingers_shown(2) and in_gesture.mode == FACE


@pytest.mark.parametrize("count", [0, 1, 3, 4, 5])
def test_other_numbers_do_nothing(in_gesture, count):
    assert not in_gesture.fingers_shown(count) and in_gesture.mode == GESTURE


def test_the_hand_has_to_go_down_before_two_fingers_count_again(in_gesture):
    c = in_gesture
    c.fingers_shown(2)
    c.face_window_over()
    assert not c.fingers_shown(3) and not c.fingers_shown(2)
    c.fingers_shown(0)
    assert c.fingers_shown(2)


def test_the_hand_of_the_next_person_counts(in_gesture):
    c = in_gesture
    c.fingers_shown(2)
    c.set_present(False)
    c.set_present(True)
    c.face_window_over()
    assert c.fingers_shown(2)


def test_dev_mode_stops_everything_else(c):
    c.set_present(True)
    assert c.set_dev_mode(LEARN) and not c.presence_driven
    assert not c.face_found() and not c.face_window_over()
    assert not c.set_present(False) and c.mode == LEARN


@pytest.mark.parametrize("present,mode", [(True, FACE), (False, IDLE)])
def test_after_dev_mode_it_continues_with_who_is_there(c, present, mode):
    c.set_dev_mode(LEARN)
    c.set_present(present)
    assert c.set_dev_mode(None) and c.mode == mode and c.presence_driven


def test_switching_off_dev_mode_that_is_not_on_does_nothing(c):
    c.set_present(True)
    c.face_found()
    assert not c.set_dev_mode(None) and c.mode == IDLE
