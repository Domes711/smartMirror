"""Reading frames of the LD2450."""

import struct

import pytest

from features.radar.constants import FRAME_FOOTER, FRAME_HEADER
from features.radar.driver import parse_frame, read_frame


def _encode_signed(value: int) -> int:
    """Wire-encode a signed LD2450 field: bit 15 set means positive, bit 15
    clear means negative, low 15 bits are the magnitude. Inverse of
    driver._decode_signed."""
    magnitude = abs(value) & 0x7FFF
    return magnitude | 0x8000 if value >= 0 else magnitude


def make_frame(targets):
    """Build a valid LD2450 **Engineering mode** frame (30 bytes).

    Layout: header(4) + 3 targets x 8 bytes + footer(2). Per target: X, Y and
    speed are each a sign-flag + magnitude 16-bit field (see _encode_signed),
    then 2 reserved bytes. `targets` is given in (x, y_mm, speed) and padded
    out to three slots with zeros.
    """
    data = b""
    for x, y_mm, speed in targets:
        data += struct.pack("<H", _encode_signed(x))
        data += struct.pack("<H", _encode_signed(y_mm))
        data += struct.pack("<H", _encode_signed(speed))
        data += bytes(2)                      # reserved
    data += bytes(24 - len(data))             # pad to 3 targets
    return FRAME_HEADER + data + FRAME_FOOTER


def test_parse_valid_frame_single_target():
    """Empty (0,0) slots are dropped, so one real target parses to one entry."""
    targets = parse_frame(make_frame([(500, 1000, 0)]))
    assert targets == [(500, 1000, 0)]


def test_parse_valid_frame_multiple_targets():
    targets = parse_frame(make_frame([(500, 1000, 0), (1200, 2000, 3)]))
    assert targets == [(500, 1000, 0), (1200, 2000, 3)]


def test_parse_valid_frame_no_target():
    assert parse_frame(make_frame([(0, 0, 0)])) == []


def test_parse_invalid_header_returns_empty():
    bad = bytes([0x00] * 4) + bytes(24) + FRAME_FOOTER
    assert parse_frame(bad) == []


def test_parse_invalid_footer_returns_empty():
    bad = FRAME_HEADER + bytes(24) + bytes([0x00, 0x00])
    assert parse_frame(bad) == []


def test_parse_wrong_length_returns_empty():
    assert parse_frame(FRAME_HEADER + bytes(24)) == []


def test_parse_frame_too_short_returns_empty():
    targets = parse_frame(bytes([0xFD, 0xFC]))
    assert targets == []


class Port:
    """A serial port with bytes prepared in advance, then silence."""

    def __init__(self, data):
        self.data = list(data)

    def read(self, _count):
        return bytes([self.data.pop(0)]) if self.data else b""


@pytest.mark.parametrize("before", [
    b"", b"\x01\x02", bytes(29), bytes(200), make_frame([(1, 2, 3)])[7:], FRAME_HEADER])
def test_a_frame_is_found_even_when_reading_starts_in_the_middle(before):
    frame = make_frame([(500, 1000, 0)])
    port = Port(before + frame + frame)
    assert read_frame(port) == frame


def test_a_silent_radar_gives_no_frame():
    assert read_frame(Port(b"")) is None
    assert read_frame(Port(bytes(50))) is None
