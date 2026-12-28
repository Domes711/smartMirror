"""Calculations over the targets of the radar: cleaning, smoothing and whether
somebody is there. No hardware, no settings, no messages.

A target is (x, y, speed), x and y in millimeters. The sensor is at (0, 0) and
y goes away from it.
"""

import math

from features.radar.constants import (
    ABSENCE_TIMEOUT_S, EXCLUSION_GRID_MM, EXCLUSION_RADIUS_MM, SMOOTH_GATE_MM,
    SMOOTH_MAX_MISSES,
)


def clean_targets(targets: list, max_range_mm: float,
                  min_speed: float) -> list:
    """Drop empty / implausible / too-slow targets before tracking & broadcast.

    This removes the spurious single-frame ghosts the LD2450 occasionally emits
    (origin (0,0), absurd distances, and — if min_speed > 0 — near-stationary
    blips).
    """
    cleaned = []
    for x, y, speed in targets:
        if x == 0 and y == 0:
            continue
        if y <= 0 or y > max_range_mm:
            continue
        if min_speed and speed < min_speed:
            continue
        cleaned.append((x, y, speed))
    return cleaned


def apply_axis(targets: list, x_offset: int = 0, invert_x: bool = False) -> list:
    """Apply mirror + origin offset so the coordinate frame matches reality."""
    out = []
    for x, y, s in targets:
        nx = -x if invert_x else x
        out.append((nx - x_offset, y, s))
    return out


def drop_excluded(targets: list, exclusions: list,
                  radius_mm: int = EXCLUSION_RADIUS_MM) -> list:
    """Drop targets sitting on a learned ghost spot (empty-room baseline)."""
    if not exclusions:
        return list(targets)
    out = []
    for x, y, s in targets:
        if any(math.hypot(x - ex, y - ey) <= radius_mm for ex, ey in exclusions):
            continue
        out.append((x, y, s))
    return out


def build_exclusions(points: list, grid_mm: int = EXCLUSION_GRID_MM) -> list:
    """Quantize baseline ghost points to a grid and de-duplicate."""
    seen, out = set(), []
    for x, y in points:
        cell = (round(x / grid_mm) * grid_mm, round(y / grid_mm) * grid_mm)
        if cell not in seen:
            seen.add(cell)
            out.append([cell[0], cell[1]])
    return out


class TargetSmoother:
    """EMA position smoothing with a deadband + nearest-neighbour association.

    Each physical target keeps a stable smoothed track across frames:
      - a raw target is matched to the nearest existing track within `gate_mm`;
      - the track is nudged toward it by `alpha` (EMA), but only if it moved more
        than `deadband_mm` (so a standing person's coords stay rock steady);
      - unmatched tracks age out after `max_misses` frames (brief hold avoids
        flicker on a dropped frame).
    Output is a list of smoothed (x, y, speed) tuples — suitable for the map and
    for presence/zone detection.
    """

    def __init__(self, alpha: float,
                 deadband_mm: float,
                 gate_mm: int = SMOOTH_GATE_MM,
                 max_misses: int = SMOOTH_MAX_MISSES):
        self.alpha = alpha
        self.deadband_mm = deadband_mm
        self.gate_mm = gate_mm
        self.max_misses = max_misses
        self._tracks = []  # [{x, y, speed, misses}]

    def reset(self) -> None:
        self._tracks = []

    def update(self, targets: list) -> list:
        matched = set()
        new_tracks = []
        for rx, ry, rspeed in targets:
            best_i, best_d = None, None
            for i, tr in enumerate(self._tracks):
                if i in matched:
                    continue
                d = math.hypot(rx - tr["x"], ry - tr["y"])
                if d <= self.gate_mm and (best_d is None or d < best_d):
                    best_i, best_d = i, d
            if best_i is None:
                new_tracks.append({"x": float(rx), "y": float(ry),
                                   "speed": rspeed, "misses": 0})
            else:
                tr = self._tracks[best_i]
                dx, dy = rx - tr["x"], ry - tr["y"]
                if math.hypot(dx, dy) > self.deadband_mm:   # outside deadband
                    tr["x"] += self.alpha * dx
                    tr["y"] += self.alpha * dy
                tr["speed"] = rspeed
                tr["misses"] = 0
                matched.add(best_i)

        # age unmatched tracks, drop the stale ones, then add new ones
        for i, tr in enumerate(self._tracks):
            if i not in matched:
                tr["misses"] += 1
        self._tracks = [tr for i, tr in enumerate(self._tracks)
                        if tr["misses"] <= self.max_misses]
        self._tracks.extend(new_tracks)

        return [(int(round(tr["x"])), int(round(tr["y"])), tr["speed"])
                for tr in self._tracks]


class PresenceTracker:
    """Somebody is there after `enter_frames` frames in the zone in a row, so
    that one ghost does not wake the mirror. They are gone after
    ABSENCE_TIMEOUT_S without a single one."""

    def __init__(self, zone: dict, enter_frames: int):
        self.zone = zone
        self.enter_frames = enter_frames
        self.is_present = False
        self._last_seen = 0.0
        self._streak = 0

    def update(self, targets: list, now: float) -> bool:
        """Returns whether somebody is there."""
        if any(abs(x) <= self.zone["x"] and 0 < y <= self.zone["y"]
               for x, y, _ in targets):
            self._last_seen = now
            self._streak += 1
            if self._streak >= self.enter_frames:
                self.is_present = True
        else:
            self._streak = 0
            if now - self._last_seen >= ABSENCE_TIMEOUT_S:
                self.is_present = False
        return self.is_present

    def reset(self) -> None:
        self.is_present = False
        self._streak = 0


def nearest_to_center(targets: list):
    """The target closest to the middle, None when there is none."""
    return min(targets, key=lambda t: abs(t[0]), default=None)
