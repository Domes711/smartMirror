"""Files for the mirror. They must be valid for Node, not only for us."""

import json
import os
import stat
import subprocess

import pytest

from features.scenes import codegen
from shared import paths


@pytest.fixture(autouse=True)
def mirror(tmp_path, monkeypatch):
    monkeypatch.setenv("MAGICMIRROR_DIR", str(tmp_path))
    return tmp_path


def scene(scene_id, profile_id, times, *modules):
    return {"sceneId": scene_id, "profileId": profile_id, "label": "x",
            "fromCron": times and times[0], "toCron": times and times[1],
            "modules": [{"profileModuleId": m, "position": p, "sort": s}
                        for m, p, s in modules]}


def module(number, name="clock", placement="region", **values):
    return {"profileModuleId": number, "profileId": 1, "moduleId": 7,
            "moduleName": name, "placement": placement, "values": values}


def node(path):
    done = subprocess.run(
        ["node", "-p", "JSON.stringify(require(process.argv[1]))", path],
        capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def test_pages_are_keyed_by_numbers_and_sorted():
    assert codegen.pages([
        scene(1, 1, None, (3, "top_left", 1), (2, "top_left", 0)),
        scene(5, 2, ("0 6 * * *", "59 8 * * *"), (12, "bottom_bar", 0)),
    ]) == {
        "defaults": {"1": [{"id": "2", "position": "top_left"},
                           {"id": "3", "position": "top_left"}]},
        "1": {},
        "2": {"5": {"from": "0 6 * * *", "to": "59 8 * * *",
                    "layout": [{"id": "12", "position": "bottom_bar"}]}}}


def test_the_mirror_can_read_the_files():
    pages = codegen.pages([scene(1, 1, None, (1, "top_left", 0))])
    modules = codegen.modules([
        module(1), module(2, "alert", "overlay"),
        module(3, "MMM-X", text="ěšč \" \\ </script> \u2028")])
    codegen.write(pages, modules)
    assert node(paths.PAGES_PATH) == pages
    assert node(paths.MODULES_JS_PATH) == modules
    assert codegen.known_modules() == {("1", "clock"), ("2", "alert"), ("3", "MMM-X")}


def test_only_the_owner_can_read_the_files_and_nothing_is_left_behind(mirror):
    codegen.write({}, [])
    folder = mirror / "config"
    assert sorted(os.listdir(folder)) == ["modules.js", "pages.js"]
    assert stat.S_IMODE((folder / "modules.js").stat().st_mode) == 0o600


def test_the_same_content_is_not_written_again():
    codegen.write({}, [])
    before = os.stat(paths.MODULES_JS_PATH).st_ino
    codegen.write({}, [])
    assert os.stat(paths.MODULES_JS_PATH).st_ino == before


@pytest.mark.parametrize("text", [None, "", "nonsense", "module.exports = [1];", "module.exports = {"])
def test_a_damaged_file_counts_as_empty(text, mirror):
    if text is not None:
        (mirror / "config").mkdir()
        (mirror / "config" / "modules.js").write_text(text)
    assert codegen.known_modules() == set()


@pytest.mark.parametrize("values,expected", [
    ({}, {}),
    ({"a": 1, "b": None, "c": False}, {"a": 1, "b": None, "c": False}),
    ({"feeds[0].url": "u", "feeds[0].title": "t"}, {"feeds": [{"url": "u", "title": "t"}]}),
    ({"auth.user": "me", "auth.password": "x"}, {"auth": {"user": "me", "password": "x"}}),
    ({"a.b[1].c": 2, "a.b[0].c": 1}, {"a": {"b": [{"c": 1}, {"c": 2}]}}),
    ({"list[5]": "x", "list[999999999]": "y"}, {"list": ["x", "y"]}),     # no gaps
    ({"grid[0][1]": 1}, {"grid": [[1]]}),
    # A value that is an object already stays as it is.
    ({"zones": [{"a.b": 1}], "map": {"x.y": 1}}, {"zones": [{"a.b": 1}], "map": {"x.y": 1}}),
    # Not a path, so it is a name.
    ({"a..b": 1, "[0]": 2, "a[x]": 3, ".a": 4, "": 5}, {"a..b": 1, "[0]": 2, "a[x]": 3, ".a": 4, "": 5}),
    # Two fields that contradict each other are not a crash.
    ({"a": 1, "a.b": 2}, {"a": {"b": 2}}),
    ({"a.b": 2, "a": 1}, {"a": 1}),
    ({"a[0]": 1, "a.b": 2}, {"a": {"0": 1, "b": 2}}),
])
def test_the_key_says_where_the_value_belongs(values, expected):
    assert codegen.module_config(values) == expected
