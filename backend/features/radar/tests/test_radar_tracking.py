"""Cleaning, smoothing and presence over targets of the radar."""

import pytest

from features.radar.constants import ABSENCE_TIMEOUT_S
from features.radar.tracking import (
    PresenceTracker, TargetSmoother, apply_axis, build_exclusions, clean_targets,
    drop_excluded, nearest_to_center,
)

IN_ZONE = [(100, 1000, 0)]


@pytest.fixture
def tracker():
    return PresenceTracker({"x": 400, "y": 1500}, enter_frames=3)


@pytest.mark.parametrize("target,expected", [
    ((400, 1500, 0), True), ((-400, 1, 0), True), ((401, 1000, 0), False),
    ((0, 1501, 0), False), ((0, 0, 0), False)])
def test_only_the_zone_counts(tracker, target, expected):
    for now in range(3):
        present = tracker.update([target], now)
    assert present is expected


def test_one_frame_is_not_enough_and_a_gap_starts_again(tracker):
    frames = [IN_ZONE, IN_ZONE, [], IN_ZONE, IN_ZONE, IN_ZONE]
    assert [tracker.update(f, n) for n, f in enumerate(frames)] == [False] * 5 + [True]


def test_somebody_is_gone_only_after_a_while(tracker):
    for now in range(3):
        tracker.update(IN_ZONE, now)
    assert tracker.update([], 2 + ABSENCE_TIMEOUT_S - 1) is True
    assert tracker.update(IN_ZONE, 50) is True       # seen again, counted from here
    assert tracker.update([], 50 + ABSENCE_TIMEOUT_S - 1) is True
    assert tracker.update([], 50 + ABSENCE_TIMEOUT_S) is False


def test_cleaning():
    targets = [(0, 0, 0), (200, 1000, 5), (100, 9000, 5), (100, -5, 5), (1, 1000, 1)]
    assert clean_targets(targets, max_range_mm=6000, min_speed=0) == [(200, 1000, 5), (1, 1000, 1)]
    assert clean_targets(targets, max_range_mm=6000, min_speed=3) == [(200, 1000, 5)]


def test_the_axis_is_mirrored_first_and_moved_then():
    assert apply_axis([(100, 5, 0)], 30, False) == [(70, 5, 0)]
    assert apply_axis([(100, 5, 0)], 30, True) == [(-130, 5, 0)]


def test_ghosts_are_rounded_and_then_ignored():
    ghosts = build_exclusions([(10, 1000), (20, 1010), (900, 2000)])
    assert ghosts == [[0, 1050], [900, 1950]]
    assert drop_excluded([(50, 1100, 0), (500, 1000, 0)], ghosts) == [(500, 1000, 0)]


def test_nearest_to_the_center():
    assert nearest_to_center([(500, 1, 0), (-100, 2, 0)]) == (-100, 2, 0)
    assert nearest_to_center([]) is None


def test_smoother_first_target_passes_through():
    s = TargetSmoother(alpha=0.5, deadband_mm=50, gate_mm=600)
    assert s.update([(200, 1000, 0)]) == [(200, 1000, 0)]


def test_smoother_ema_pulls_partway():
    s = TargetSmoother(alpha=0.5, deadband_mm=50, gate_mm=600)
    s.update([(200, 1000, 0)])                 # track at (200,1000)
    out = s.update([(400, 1000, 0)])           # move 200mm -> EMA half-way
    assert out == [(300, 1000, 0)]             # 200 + 0.5*(400-200)


def test_smoother_deadband_holds_position():
    s = TargetSmoother(alpha=0.5, deadband_mm=50, gate_mm=600)
    s.update([(200, 1000, 0)])
    out = s.update([(230, 1000, 0)])           # 30mm move < 50mm deadband
    assert out == [(200, 1000, 0)]             # unchanged


def test_smoother_separate_tracks_beyond_gate():
    s = TargetSmoother(alpha=0.5, deadband_mm=50, gate_mm=600)
    s.update([(200, 1000, 0)])
    out = s.update([(200, 1000, 0), (-1500, 1000, 0)])  # 2nd is far -> new track
    assert len(out) == 2


def test_smoother_drops_stale_track():
    s = TargetSmoother(alpha=0.5, deadband_mm=50, gate_mm=600, max_misses=2)
    s.update([(200, 1000, 0)])
    s.update([]); s.update([])                 # 2 misses -> still alive
    out = s.update([])                          # 3rd miss -> dropped
    assert out == []
