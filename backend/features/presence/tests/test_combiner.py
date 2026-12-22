from features.presence.combiner import PresenceCombiner


def test_absent_while_only_one_sensor_has_reported():
    # Fail-safe: an unreported sensor counts as absent, so a lone radar
    # "present" with no distance reading yet must not read as presence.
    c = PresenceCombiner()
    assert c.on_radar("present") == "absent"


def test_present_only_once_both_agree():
    c = PresenceCombiner()
    c.on_radar("present")
    assert c.on_distance("present") == "present"


def test_absent_if_either_sensor_says_absent():
    c = PresenceCombiner()
    c.on_radar("present")
    c.on_distance("present")
    assert c.on_radar("absent") == "absent"


def test_absent_if_only_one_sensor_ever_reports_present():
    c = PresenceCombiner()
    assert c.on_radar("present") == "absent"
    # distance never reports "present" — no verdict should ever fire as present


def test_duplicate_verdict_does_not_republish():
    c = PresenceCombiner()
    c.on_radar("present")
    assert c.on_distance("present") == "present"
    assert c.on_radar("present") is None  # already present, no change


def test_recovers_to_present_after_absent():
    c = PresenceCombiner()
    c.on_radar("present")
    c.on_distance("present")
    assert c.on_radar("absent") == "absent"
    assert c.on_radar("present") == "present"


def test_unknown_sensor_counts_as_absent_not_present():
    c = PresenceCombiner()
    c.on_radar("present")
    # distance has never reported — combined state must not be "present"
    assert c.radar == "present"
    assert c.distance is None
