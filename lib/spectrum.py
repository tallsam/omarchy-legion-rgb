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
