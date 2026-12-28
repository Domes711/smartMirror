"""The LD2450 radar on the serial port. The only place that reads it."""

import logging
import struct

from features.radar.constants import (
    FRAME_FOOTER, FRAME_HEADER, FRAME_LEN, SERIAL_BAUD, SERIAL_DEVICE,
    SERIAL_TIMEOUT_S,
)

log = logging.getLogger(__name__)


class Radar:
    def __init__(self):
        import serial      # only on the mirror
        self._port = serial.Serial(SERIAL_DEVICE, SERIAL_BAUD,
                                   timeout=SERIAL_TIMEOUT_S)
        log.info("listening on %s", SERIAL_DEVICE)

    def read_targets(self) -> list:
        """Wait for one frame. No target when the radar is silent, so a pulled
        out cable looks like an empty room."""
        frame = read_frame(self._port)
        return parse_frame(frame) if frame else []


def read_frame(port) -> bytes | None:
    """One complete frame, None when nothing comes for SERIAL_TIMEOUT_S."""
    buffer = b""
    while True:
        byte = port.read(1)
        if not byte:
            return None
        buffer += byte
        if len(buffer) < FRAME_LEN:
            continue
        if buffer[-FRAME_LEN:].startswith(FRAME_HEADER) and buffer.endswith(FRAME_FOOTER):
            return buffer[-FRAME_LEN:]
        # Started in the middle of a frame, keep only what can still be one.
        start = buffer.find(FRAME_HEADER, 1)
        buffer = buffer[start:] if start >= 0 else buffer[-(FRAME_LEN - 1):]


def _decode_signed(raw: int) -> int:
    """LD2450 encodes signed fields as sign-flag + magnitude, not two's
    complement: bit 15 set means positive, bit 15 clear means negative, and
    the low 15 bits are the magnitude."""
    magnitude = raw & 0x7FFF
    return magnitude if (raw & 0x8000) else -magnitude


def parse_frame(data: bytes) -> list:
    """Parse LD2450 Engineering mode frame. Returns list of (x, y, speed) tuples.

    Frame structure (30 bytes):
    - Header: AA FF 03 00 (4 bytes)
    - Target 1: X(2) Y(2) Speed(2) Reserved(2) = 8 bytes
    - Target 2: X(2) Y(2) Speed(2) Reserved(2) = 8 bytes
    - Target 3: X(2) Y(2) Speed(2) Reserved(2) = 8 bytes
    - Footer: 55 CC (2 bytes)

    X, Y and speed are all sign-flag + magnitude 16-bit fields (see
    _decode_signed) — not plain unsigned, and Y is not a single cm byte.
    """
    if len(data) != FRAME_LEN:
        return []
    if data[:4] != FRAME_HEADER:
        return []
    if data[28:30] != FRAME_FOOTER:
        return []

    # Extract payload (24 bytes = 3 targets × 8 bytes each)
    payload = data[4:28]
    targets = []

    for i in range(0, 24, 8):  # 3 targets, 8 bytes each
        x = _decode_signed(struct.unpack_from('<H', payload, i)[0])     # mm
        y = _decode_signed(struct.unpack_from('<H', payload, i + 2)[0]) # mm
        speed = _decode_signed(struct.unpack_from('<H', payload, i + 4)[0])
        # Bytes i+6, i+7 - unknown/reserved (resolution, per datasheet)

        # Filter out empty targets (0,0)
        if x != 0 or y != 0:
            targets.append((x, y, speed))

    return targets
