"""Settings of devices: defaults, saving, falling back and resetting."""

import pytest

from features.data import defaults

# As listed in docs/v1/database.md, Default settings.
EXPECTED = {
    "camera": {
        "rotation": 180, "resolutionWidth": 640, "resolutionHeight": 480,
        "framerate": 15, "recognitionTolerance": 0.5, "brightness": 0.0,
        "contrast": 1.0, "saturation": 1.0, "sharpness": 1.0,
        "autoExposure": True, "exposureTimeUs": None, "exposureValue": 0.0,
        "autoWhiteBalance": True, "awbMode": "Auto", "analogueGain": None,
        "noiseReduction": "Fast"},
    "radar": {
        "zone": {"x": 400, "y": 1500}, "xOffset": 0, "invertX": False,
        "enterFrames": 3, "maxRangeMm": 6000, "minSpeed": 0, "alpha": 0.3,
        "deadbandMm": 60, "exclusions": []},
    "distance": {"warnCm": 30, "maxRangeCm": 400, "avgWindowMs": 1000,
                 "absentAfterN": 3},
    "mic": {"device": "default", "satelliteName": "Smart Mirror",
            "wakeWord": "ok_nabu", "inputGain": 80},
    "speaker": {"device": "default", "volume": 60},
    "display": {"brightnessDay": 80, "offDelayS": 30},
    "core": {"dimTimeoutS": 30},
}


def profile_of(device):
    return 2 if device in defaults.PER_PROFILE else None


# --------------------------------------------------------------------------- #
# reading
# --------------------------------------------------------------------------- #
def test_every_device_is_covered():
    assert set(defaults.SETTINGS) == set(EXPECTED)


@pytest.mark.parametrize("device", EXPECTED)
def test_an_empty_database_gives_the_defaults_from_code(service, device):
    assert service.config_get(device, profile_of(device)) == EXPECTED[device]


@pytest.mark.parametrize("device", EXPECTED)
def test_every_default_can_be_saved(service, device):
    service.config_save(device, EXPECTED[device], profile_of(device))
    assert service.config_get(device, profile_of(device)) == EXPECTED[device]


def test_a_returned_default_can_be_changed_without_harm(service):
    service.config_get("radar")["exclusions"].append([1, 2])
    assert service.config_get("radar")["exclusions"] == []


@pytest.mark.parametrize("device,key,default,person,code", [
    ("display", "brightnessDay", 70, 60, 80),
    ("core", "dimTimeoutS", 50, 20, 30),
])
def test_a_missing_value_falls_back_to_the_default_profile_and_then_to_the_code(
        service, device, key, default, person, code):
    assert service.config_get(device, 2)[key] == code
    service.config_save(device, {key: default}, 1)
    assert service.config_get(device, 2)[key] == default
    service.config_save(device, {key: person}, 2)
    assert service.config_get(device, 2)[key] == person
    assert service.config_get(device, 1)[key] == default


def test_a_person_does_not_get_values_of_another_person(service):
    other = service.profile_create("Other")
    service.config_save("display", {"brightnessDay": 10}, other)
    assert service.config_get("display", 2)["brightnessDay"] == 80


def test_a_setting_without_a_default_appears_only_when_saved(service):
    assert "contrast" not in service.config_get("display", 2)
    service.config_save("display", {"contrast": 70}, 2)
    assert service.config_get("display", 2)["contrast"] == 70


def test_a_row_with_a_setting_removed_from_the_code_is_ignored(service, data_db):
    with data_db.tx() as conn:
        conn.execute("INSERT INTO radar_config(key, value) VALUES ('old', '1')")
    assert service.config_get("radar") == EXPECTED["radar"]


# --------------------------------------------------------------------------- #
# saving
# --------------------------------------------------------------------------- #
def test_saving_leaves_the_other_settings_alone(service):
    service.config_save("radar", {"xOffset": 120})
    service.config_save("radar", {"maxRangeMm": 5000})
    assert service.config_get("radar") == {
        **EXPECTED["radar"], "xOffset": 120, "maxRangeMm": 5000}


def test_saving_again_replaces_the_value(service, data_db):
    service.config_save("mic", {"inputGain": 10})
    service.config_save("mic", {"inputGain": 20})
    assert service.config_get("mic")["inputGain"] == 20
    assert data_db.one("SELECT COUNT(*) FROM mic_config")[0] == 1


def test_null_is_a_real_value_where_it_is_allowed(service):
    service.config_save("camera", {"exposureTimeUs": 8000})
    service.config_save("camera", {"exposureTimeUs": None})
    assert service.config_get("camera")["exposureTimeUs"] is None


def test_usual_names_of_the_assistant_are_accepted(service):
    values = {"satelliteName": "Zrcadlo v koupelně 2", "wakeWord": "hey_jarvis",
              "device": "plughw:CARD=ET201,DEV=0"}
    service.config_save("mic", values)
    assert values.items() <= service.config_get("mic").items()


@pytest.mark.parametrize("value", [30, 300])
def test_off_delay_accepts_the_limits(service, value):
    service.config_save("display", {"offDelayS": value}, 2)
    assert service.config_get("display", 2)["offDelayS"] == value


@pytest.mark.parametrize("value", [5, 29, 301])
def test_off_delay_outside_the_limits_is_refused(service, refused, value):
    refused("invalidInput", service.config_save, "display", {"offDelayS": value}, 2)
    assert service.config_get("display", 2)["offDelayS"] == 30


def test_one_wrong_value_cancels_the_whole_save(service, refused, data_db):
    refused("invalidInput", service.config_save, "display",
            {"brightnessDay": 60, "offDelayS": 5}, 2)
    assert data_db.one("SELECT COUNT(*) FROM display_config")[0] == 0


@pytest.mark.parametrize("device,values", [
    ("radar", {"unknown": 1}),
    ("radar", {"x_offset": 1}),
    ("radar", {"xOffset": "120"}),
    ("radar", {"xOffset": None}),
    ("radar", {"alpha": float("nan")}),
    ("radar", {"invertX": 1}),
    ("radar", {"enterFrames": True}),
    ("radar", {"enterFrames": 2.5}),
    ("radar", {"zone": {"x": 400}}),
    ("radar", {"exclusions": [[1, 2, 3]]}),
    ("mic", {"inputGain": 101}),
    ("mic", {"wakeWord": " "}),
    ("mic", {"satelliteName": "x|e;id #"}),
    ("mic", {"satelliteName": "it's"}),
    ("mic", {"device": "a\nExecStart=/bin/sh"}),
    ("speaker", {"volume": -1}),
    ("speaker", {}),
    ("speaker", None),
    ("speaker", ["volume"]),
])
def test_a_wrong_value_is_refused(service, refused, device, values):
    refused("invalidInput", service.config_save, device, values)


# --------------------------------------------------------------------------- #
# resetting
# --------------------------------------------------------------------------- #
def test_resetting_one_person_does_not_change_another(service):
    service.config_save("display", {"brightnessDay": 70}, 1)
    service.config_save("display", {"brightnessDay": 60}, 2)
    service.config_reset("display", 2)
    assert service.config_get("display", 2)["brightnessDay"] == 70
    assert service.config_get("display", 1)["brightnessDay"] == 70


def test_resetting_a_shared_device_returns_the_defaults_from_code(service):
    service.config_save("radar", {"xOffset": 120})
    service.config_save("mic", {"inputGain": 10})
    service.config_reset("radar")
    assert service.config_get("radar") == EXPECTED["radar"]
    assert service.config_get("mic")["inputGain"] == 10


# --------------------------------------------------------------------------- #
# device and profile, the same for all three operations
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("operation", ["config_get", "config_save", "config_reset"])
@pytest.mark.parametrize("code,device,profile_id", [
    ("invalidInput", "toaster", None),
    ("invalidInput", None, None),
    ("invalidInput", ["radar"], None),
    ("invalidInput", "radar", 2),
    ("invalidInput", "display", None),
    ("invalidInput", "display", "2"),
    ("notFound", "display", 99),
])
def test_a_wrong_device_or_profile_is_refused(
        service, refused, operation, code, device, profile_id):
    args = ({"xOffset": 1},) if operation == "config_save" else ()
    refused(code, getattr(service, operation), device, *args, profile_id=profile_id)
