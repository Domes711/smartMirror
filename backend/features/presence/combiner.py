"""Pure decision logic for combining radar + distance into one presence
verdict — no MQTT, no threading. Mirrors features/radar/daemon.py's
PresenceTracker split: the transport lives in daemon.py, the decision lives
here so it's unit-testable with no broker.

Each sensor used to drive camera/display/core directly and independently —
a radar-only or distance-only ghost reading could wake the mirror on its
own. This requires both: "present" only once both sensors last reported
"present"; "absent" the moment either one does, or hasn't reported in yet
(fail-safe — losing track of either sensor should never leave the mirror
stuck awake, and a sensor that hasn't spoken yet is no different from one
reporting absent).
"""

UNKNOWN = None  # no reading from this sensor yet


class PresenceCombiner:
    def __init__(self):
        self.radar = UNKNOWN
        self.distance = UNKNOWN
        self._last_verdict = None  # "present" | "absent" | None (not yet decided)

    def _combined(self) -> str | None:
        """Both must have reported in, and both must say "present" —
        otherwise "absent" (fail-safe: an unknown sensor counts as absent,
        not present)."""
        if self.radar == "present" and self.distance == "present":
            return "present"
        if self.radar is UNKNOWN and self.distance is UNKNOWN:
            return None  # nothing reported yet — no verdict to publish
        return "absent"

    def on_radar(self, payload: str) -> str | None:
        """Feed a radar/presence event. Returns the new combined verdict to
        publish, or None if it didn't change (including "no verdict yet")."""
        self.radar = payload
        return self._update()

    def on_distance(self, payload: str) -> str | None:
        """Feed a distance/presence event. Same return contract as on_radar."""
        self.distance = payload
        return self._update()

    def _update(self) -> str | None:
        verdict = self._combined()
        if verdict is None or verdict == self._last_verdict:
            return None
        self._last_verdict = verdict
        return verdict
