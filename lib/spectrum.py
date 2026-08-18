"""Lenovo Legion Spectrum HID protocol (ITE 8258).

Byte-building, device I/O, and protocol operations.
"""

import array
import fcntl
import glob
import os
import struct
import time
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

# Effects the controller animates itself, usable in `effect` mode. Everything
# except `static` — that name is reserved for the three non-animated modes
# (accent, layered, palette); offering it here too would be incoherent.
#
# `type` is reactive (lights a key as you press it) rather than continuously
# animated, but it's still a legitimate `effect`-mode selection. `audio-bounce`
# and `audio-ripple` are exposed because the hardware advertises them, but
# they are unverified on this machine — this plugin never configures an audio
# source for the controller, so they may do nothing. See README.
ANIMATED_EFFECTS = (
    "screw-rainbow",
    "rainbow-wave",
    "color-change",
    "color-pulse",
    "color-wave",
    "smooth",
    "rain",
    "ripple",
    "audio-bounce",
    "audio-ripple",
    "type",
)

# Which of the optional effect parameters each effect type consumes, from the
# upstream reference implementation this protocol was reverse-engineered
# from. `build_effect`'s speed/direction/clockwise all default to 0, but 0 is
# not a valid *direction* (1-4) — so an effect that reads direction but is
# never given one animates with an out-of-range value. `effect_params()`
# below is the single place that knows which effect wants which parameter,
# so callers (`render.py`) don't have to special-case effect names themselves.
_USES_SPEED = frozenset({
    "screw-rainbow", "rainbow-wave", "color-change", "color-pulse",
    "color-wave", "smooth", "rain", "ripple", "type",
})
_USES_DIRECTION = frozenset({"color-wave", "rainbow-wave"})
_USES_CLOCKWISE = frozenset({"screw-rainbow"})

# Direction byte values, per the reference implementation.
DIRECTION_UP = 1
DIRECTION_DOWN = 2
DIRECTION_RIGHT = 3
DIRECTION_LEFT = 4

# No user-facing direction/clockwise setting exists yet (deliberately not
# added by this change) — these are just fixed, in-range values so
# direction/clockwise-consuming effects animate instead of receiving the
# invalid 0 default.
_DEFAULT_DIRECTION = DIRECTION_RIGHT
_DEFAULT_CLOCKWISE = 1

# A horizontal wave crosses the 20-column axis; a vertical one crosses only
# 8 rows (the matrix `0xC4` reports). At the same speed setting the
# horizontal takes roughly 2.5x as long to traverse, so it reads as
# sluggish next to a vertical wave the user set identically.
#
# Higher speed values are faster (verified on hardware: speed 4 is visibly
# quicker than speed 1). The scale is only 0-4, so the 2.5x distance ratio
# cannot be compensated exactly; one step is the largest correction the
# scale affords without pinning every horizontal wave to the maximum.
_HORIZONTAL_DIRECTIONS = frozenset({DIRECTION_LEFT, DIRECTION_RIGHT})
_HORIZONTAL_SPEED_BOOST = 1
MAX_SPEED = 4


def effect_params(effect_type: str, speed: int) -> dict:
    """Resolve speed/direction/clockwise for one named effect type.

    Parameters the effect doesn't use are zeroed (matching `build_effect`'s
    own defaults); parameters it does use but that have no user-facing
    setting get a fixed, valid value instead of an out-of-range 0.
    """
    direction = _DEFAULT_DIRECTION if effect_type in _USES_DIRECTION else 0
    resolved_speed = speed if effect_type in _USES_SPEED else 0
    if direction in _HORIZONTAL_DIRECTIONS:
        resolved_speed = min(resolved_speed + _HORIZONTAL_SPEED_BOOST, MAX_SPEED)
    return {
        "speed": resolved_speed,
        "direction": direction,
        "clockwise": _DEFAULT_CLOCKWISE if effect_type in _USES_CLOCKWISE else 0,
    }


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


MIN_PROFILE = 1
MAX_PROFILE = 7

_HIDIOCSFEATURE = lambda size: 0xC0004806 | (size << 16)  # noqa: E731
_HIDIOCGFEATURE = lambda size: 0xC0004807 | (size << 16)  # noqa: E731


class DeviceNotFound(RuntimeError):
    """No Legion Spectrum controller present."""


def find_device_path() -> str | None:
    """Locate the hidraw node exposing the vendor 0xFF89 usage page."""
    want_vid = f"{layout.VENDOR_ID:04X}"
    want_pid = f"{layout.PRODUCT_ID:04X}"
    for node in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        try:
            with open(f"{node}/device/uevent") as handle:
                uevent = handle.read().upper()
            if want_vid not in uevent or want_pid not in uevent:
                continue
            with open(f"{node}/device/report_descriptor", "rb") as handle:
                if b"\x06\x89\xff" in handle.read():
                    return f"/dev/{os.path.basename(node)}"
        except OSError:
            continue
    return None


class HidIo:
    """Real hidraw backend. Use as a context manager."""

    def __init__(self, path: str | None = None):
        self.path = path or find_device_path()
        if not self.path:
            raise DeviceNotFound(
                f"no {layout.VENDOR_ID:04x}:{layout.PRODUCT_ID:04x} controller found"
            )
        self.fd: int | None = None

    def __enter__(self) -> "HidIo":
        try:
            self.fd = os.open(self.path, os.O_RDWR)
        except PermissionError as exc:
            raise DeviceNotFound(
                f"{self.path} is not writable — run 'omarchy-legion-rgb install-udev'"
            ) from exc
        return self

    def __exit__(self, *exc_info) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def set_feature(self, data: bytes) -> None:
        buf = array.array("B", data)
        fcntl.ioctl(self.fd, _HIDIOCSFEATURE(REPORT_SIZE), buf)

    def get_feature(self) -> bytes:
        buf = array.array("B", [REPORT_ID] + [0] * (REPORT_SIZE - 1))
        fcntl.ioctl(self.fd, _HIDIOCGFEATURE(REPORT_SIZE), buf)
        return bytes(buf)


class Device:
    """Protocol operations over an injectable I/O backend."""

    def __init__(self, io, sleep=time.sleep):
        self.io = io
        self._sleep = sleep

    def set_feature(self, data: bytes) -> None:
        self.io.set_feature(data)

    def get_feature(self) -> bytes:
        return self.io.get_feature()

    def query(self, op: int, payload: bytes = b"") -> bytes:
        self.set_feature(request(op, payload))
        return self.get_feature()

    def read_effect(self) -> bytes:
        return self.query(OP_EFFECT)

    def current_profile(self) -> int:
        return self.query(OP_PROFILE)[4]

    def select_profile(self, profile: int) -> None:
        if not MIN_PROFILE <= profile <= MAX_PROFILE:
            raise ValueError(f"profile must be {MIN_PROFILE}-{MAX_PROFILE}, got {profile}")
        self.set_feature(request(OP_PROFILE_CHANGE, bytes([profile])))
        # The switch is not synchronous; writing immediately after it was
        # observed landing in the previously selected slot.
        self._sleep(0.2)

    def set_brightness(self, level: int) -> None:
        self.set_feature(request(OP_BRIGHTNESS, bytes([max(0, min(9, level))])))

    def write_effects(self, profile: int, effects) -> None:
        packet = build_effect_packet(profile, effects)
        self.select_profile(profile)  # Validates profile range
        self.set_feature(packet)
