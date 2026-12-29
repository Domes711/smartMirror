"""README from the internet."""

import io

import pytest

from features.modules import readme


@pytest.fixture(autouse=True)
def empty_mirror(tmp_path, monkeypatch):
    monkeypatch.setenv("MAGICMIRROR_DIR", str(tmp_path))


@pytest.mark.parametrize("url,raw", [
    ("https://github.com/a/b", "https://raw.githubusercontent.com/a/b/HEAD/"),
    ("https://github.com/a/b.git", "https://raw.githubusercontent.com/a/b/HEAD/"),
    ("https://gitlab.com/a/b/", "https://gitlab.com/a/b/-/raw/HEAD/"),
    ("https://example.org/a/b", ""), ("", ""), (None, "")])
def test_the_address_of_files(url, raw):
    assert readme.raw_address(url) == raw


def test_other_spellings_are_tried(monkeypatch):
    asked = []

    def urlopen(request, timeout):
        asked.append(request.full_url.rsplit("/", 1)[1])
        if asked[-1] == "README.md":
            raise OSError("404")
        return io.BytesIO("# Ahoj".encode())
    monkeypatch.setattr(readme.urllib.request, "urlopen", urlopen)
    assert readme.read("MMM-X", "https://github.com/a/b") == (
        "# Ahoj", "https://raw.githubusercontent.com/a/b/HEAD/")
    assert asked == ["README.md", "readme.md"]


def test_without_the_internet_it_is_empty(monkeypatch):
    monkeypatch.setattr(readme.urllib.request, "urlopen",
                        lambda *_, **__: (_ for _ in ()).throw(OSError()))
    assert readme.read("MMM-X", "https://github.com/a/b") == ("", "")
