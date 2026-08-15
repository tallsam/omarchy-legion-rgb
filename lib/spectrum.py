"""Lenovo Legion Spectrum HID protocol (ITE 8258).

Pure byte-building — nothing here touches a device.
"""

import struct
from collections.abc import Iterable, Sequence

from . import layout

REPORT_SIZE = 960
REPORT_ID = 0x07

OP_AURORA_SEND_BITMAP = 0xA1
OP_GET_LOGO_STATUS = 0xA5
OP_LOGO_STATUS = 0xA6
OP_KEY_COUNT = 0xC4
OP_KEY_PAGE = 0xC5
OP_PROFILE_CHANGE = 0xC8
OP_PROFILE_DEFAULT = 0xC9
OP_PROFILE = 0xCA
OP_EFFECT_CHANGE = 0xCB
OP_EFFECT = 0xCC
OP_GET_BRIGHTNESS = 0xCD
OP_BRIGHTNESS = 0xCE
OP_AURORA_START_STOP = 0xD0
OP_COMPATIBILITY = 0xD1

EFFECTS = {
    "screw-rainbow": 1,
    "rainbow-wave": 2,
    "color-change": 3,
    "color-pulse": 4,
    "color-wave": 5,
    "smooth": 6,
    "rain": 7,
    "ripple": 8,
    "audio-bounce": 9,
    "audio-ripple": 10,
    "static": 11,
    "type": 12,
}

# Effects the controller animates itself, usable in `effect` mode.
ANIMATED_EFFECTS = ("color-pulse", "color-wave", "smooth", "rain", "ripple", "rainbow-wave")

Color = tuple[int, int, int]


def header(op: int, size: int = 0xC0) -> bytes:
    return bytes([REPORT_ID, op, size & 0xFF, 0x03])


def request(op: int, payload: bytes = b"") -> bytes:
    hdr = header(op)
    if len(hdr) + len(payload) > REPORT_SIZE:
        raise ValueError(
            f"request payload is {len(hdr) + len(payload)} bytes, exceeds the {REPORT_SIZE}-byte report"
        )
    return (hdr + payload).ljust(REPORT_SIZE, b"\x00")


def build_effect(
    effect_no: int,
    effect_type: int,
    colors: Sequence[Color],
    keycodes: Iterable[int],
    speed: int = 0,
    direction: int = 0,
    clockwise: int = 0,
) -> bytes:
    """Build one effect blob. Raises if any keycode is unverified."""
    codes = layout.validate(keycodes)
    color_mode = 0x02 if colors else 0x01
    out = bytes([effect_no])
    out += bytes([
        0x06, 0x01, effect_type,
        0x02, speed,
        0x03, clockwise,
        0x04, direction,
        0x05, color_mode,
        0x06, 0x00,
    ])
    out += bytes([len(colors)])
    for r, g, b in colors:
        out += bytes([r, g, b])
    out += bytes([len(codes)])
    for code in codes:
        out += struct.pack("<H", code)
    return out


def build_effect_packet(profile: int, effects: Sequence[bytes]) -> bytes:
    """Wrap effect blobs into a full 0xCB write."""
    payload = bytes([profile, 0x01, 0x01]) + b"".join(effects)
    packet = header(OP_EFFECT_CHANGE) + payload
    if len(packet) > REPORT_SIZE:
        raise ValueError(
            f"effect packet is {len(packet)} bytes, exceeds the {REPORT_SIZE}-byte report"
        )
    return packet.ljust(REPORT_SIZE, b"\x00")


def parse_keycodes(response: bytes) -> list[int]:
    """Extract the keycode list from the first effect of a 0xCC readback."""
    off = 7          # [07 cc c0 03] + [profile, 01, 01]
    off += 1         # effect number
    off += 13        # effect header block
    n_colors = response[off]
    off += 1 + 3 * n_colors
    n_keys = response[off]
    off += 1
    return [struct.unpack_from("<H", response, off + 2 * i)[0] for i in range(n_keys)]
