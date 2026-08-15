"""Verified LED layout for the Legion Pro 7 16IRX8 (ITE 8258, 048d:c988).

Every keycode here was read off the hardware. The controller does not reject
unknown keycodes — it lets colour bleed across the whole surface — so nothing
outside these tables may ever be emitted.
"""

from collections.abc import Iterable

VENDOR_ID = 0x048D
PRODUCT_ID = 0xC988

KEYBOARD_KEYS = [
    0x0001, 0x0002, 0x0003, 0x0004, 0x0005, 0x0006, 0x0007, 0x0008,
    0x0009, 0x000A, 0x000B, 0x000C, 0x000D, 0x000E, 0x000F, 0x0010,
    0x0011, 0x0012, 0x0013, 0x0014, 0x0016, 0x0017, 0x0018, 0x0019,
    0x001A, 0x001B, 0x001C, 0x001D, 0x001E, 0x001F, 0x0020, 0x0021,
    0x0022, 0x0026, 0x0027, 0x0028, 0x0029, 0x0038, 0x0040, 0x0042,
    0x0043, 0x0044, 0x0045, 0x0046, 0x0047, 0x0048, 0x0049, 0x004A,
    0x004B, 0x004C, 0x004D, 0x004E, 0x004F, 0x0050, 0x0051, 0x0055,
    0x0058, 0x0059, 0x005A, 0x005B, 0x005C, 0x005D, 0x005F, 0x0068,
    0x006A, 0x006D, 0x006E, 0x006F, 0x0070, 0x0071, 0x0072, 0x0073,
    0x0074, 0x0075, 0x0076, 0x0077, 0x0079, 0x007B, 0x007C, 0x007F,
    0x0080, 0x0082, 0x0083, 0x0087, 0x0088, 0x008D, 0x008E, 0x0090,
    0x0092, 0x0096, 0x0097, 0x0098, 0x009A, 0x009B, 0x009C, 0x009D,
    0x009F, 0x00A1, 0x00A3, 0x00A5, 0x00A7,
]

STRIP_KEYS = [0x01F5, 0x01F6, 0x01F7, 0x01F8, 0x01F9, 0x01FA]

ALL_KEYS = KEYBOARD_KEYS + STRIP_KEYS

_VERIFIED = frozenset(ALL_KEYS)


class UnknownKeycodeError(ValueError):
    """Raised when a keycode outside the verified set would be emitted."""


def validate(keycodes: Iterable[int]) -> list[int]:
    """Return keycodes as a list, or raise if any is unverified."""
    codes = list(keycodes)
    unknown = sorted({c for c in codes if c not in _VERIFIED})
    if unknown:
        raise UnknownKeycodeError(
            "refusing to emit unverified keycodes: "
            + ", ".join(hex(c) for c in unknown)
        )
    return codes


# `tools/probe-keymap.py` was run against the real controller. 0xC5 returned
# byte-identical data for rows 0 and 2-7 (only row 1 differed) even with a
# settling delay and a double-read agreement check — the same stale-buffer
# behaviour seen in the earlier spike, just now stable enough to fool a naive
# double-read. The union of all "stable" rows covered only 36 of the 101
# verified keycodes, so the row map does not reconcile with ground truth and
# is not usable. Regions are cut from keycode bands instead. Keycodes run
# roughly row-major, so these approximate physical rows without depending on
# a matrix read.
REGION_ORDER = ("function", "number", "upper", "home", "lower", "modifier")

_BANDS = {
    "function": (0x0001, 0x0014),
    "number": (0x0016, 0x0028),
    "upper": (0x0029, 0x004F),
    "home": (0x0050, 0x0077),
    "lower": (0x0079, 0x0098),
    "modifier": (0x009A, 0x00A7),
}

REGIONS = {
    name: [k for k in KEYBOARD_KEYS if low <= k <= high]
    for name, (low, high) in _BANDS.items()
}
