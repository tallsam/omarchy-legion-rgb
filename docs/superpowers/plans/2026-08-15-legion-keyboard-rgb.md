# Omarchy Legion RGB Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An Omarchy plugin that drives the Legion Spectrum keyboard and front strip, following the active theme automatically and offering a picker and CLI for manual control.

**Architecture:** Three pure-Python libraries (protocol, theme, layout) with device I/O behind an injectable seam, a CLI on top, and QML that only ever shells out to the CLI. No daemon — the plugin owns hardware profile slot 7 and the controller holds state between invocations.

**Tech Stack:** Python 3.13+ (stdlib only — `fcntl`, `struct`, `array`, `json`, `tomllib`), pytest, Quickshell/QML, bash.

**Spec:** `docs/superpowers/specs/2026-08-15-legion-keyboard-rgb-design.md`

## Global Constraints

- Target hardware only: USB `048d:c988` (ITE 8258) on a Legion Pro 7 16IRX8. Refuse to run on any other product ID rather than guessing.
- HID feature reports are **exactly 960 bytes**, report ID `0x07`. Request header is `[0x07, op, 0xC0, 0x03]`.
- **Only verified keycodes may ever be emitted.** Unknown keycodes bleed colour across the whole surface instead of erroring. `layout.validate()` guards every emission path.
- **Never write to a profile slot other than the configured one** (default 7). Slots 1–6 hold the user's own profiles.
- Profile selection is asynchronous: sleep 200 ms between `0xC8` and any following write.
- Verified LED sets: 101 keyboard keycodes `0x0001`–`0x00a7`; 6 front-strip keycodes `0x01f5`–`0x01fa`. `0x05dd` exists in the protocol but is dark on this model — it is **not** in the verified set.
- Theme colours resolve from `~/.local/state/omarchy/current/theme/colors.toml`, falling back to `~/.config/omarchy/current/theme/colors.toml`.
- Stdlib only. No third-party runtime dependencies — this runs from a boot hook.
- Plugin id is `sam.legion-rgb`. Config file is `~/.config/omarchy/legion-rgb.json`.

---

### Task 1: Project scaffold and verified layout table

**Files:**
- Create: `lib/__init__.py`, `lib/layout.py`
- Create: `test/test_layout.py`
- Create: `pytest.ini`

**Interfaces:**
- Consumes: nothing
- Produces: `layout.VENDOR_ID`, `layout.PRODUCT_ID`, `layout.KEYBOARD_KEYS` (list[int], 101 items), `layout.STRIP_KEYS` (list[int], 6 items), `layout.ALL_KEYS` (list[int], 107 items), `layout.UnknownKeycodeError`, `layout.validate(keycodes: Iterable[int]) -> list[int]`

- [ ] **Step 1: Write the failing test**

```python
# test/test_layout.py
import pytest
from lib import layout


def test_keyboard_has_101_verified_keys():
    assert len(layout.KEYBOARD_KEYS) == 101
    assert layout.KEYBOARD_KEYS[0] == 0x0001
    assert layout.KEYBOARD_KEYS[-1] == 0x00A7
    assert len(set(layout.KEYBOARD_KEYS)) == 101


def test_strip_has_six_verified_leds():
    assert layout.STRIP_KEYS == [0x01F5, 0x01F6, 0x01F7, 0x01F8, 0x01F9, 0x01FA]


def test_all_keys_is_keyboard_plus_strip():
    assert layout.ALL_KEYS == layout.KEYBOARD_KEYS + layout.STRIP_KEYS
    assert len(layout.ALL_KEYS) == 107


def test_validate_accepts_verified_keycodes():
    assert layout.validate([0x0001, 0x01F5]) == [0x0001, 0x01F5]


def test_validate_rejects_the_phantom_logo():
    # 0x05dd is accepted by the controller but dark on the 16IRX8.
    with pytest.raises(layout.UnknownKeycodeError) as exc:
        layout.validate([0x0001, 0x05DD])
    assert "0x5dd" in str(exc.value)


def test_validate_rejects_unverified_keycodes():
    with pytest.raises(layout.UnknownKeycodeError):
        layout.validate([0x03E9])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/sam/code/omarchy-legion-rgb && python -m pytest test/test_layout.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'lib'`

- [ ] **Step 3: Write minimal implementation**

```ini
# pytest.ini
[pytest]
testpaths = test
# Puts the repo root and test/ on sys.path so `from lib import ...` and
# `from conftest import ...` both resolve without an installed package.
pythonpath = . test
```

```python
# lib/__init__.py
```

```python
# lib/layout.py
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest test/test_layout.py -v`
Expected: 6 passed

- [ ] **Step 5: Commit**

```bash
git add pytest.ini lib/__init__.py lib/layout.py test/test_layout.py
git commit -m "feat: verified LED layout table with unverified-keycode guard"
```

---

### Task 2: Protocol packet building

**Files:**
- Create: `lib/spectrum.py`
- Create: `test/test_spectrum.py`

**Interfaces:**
- Consumes: `layout.validate`
- Produces: `spectrum.REPORT_SIZE` (960), `spectrum.REPORT_ID` (0x07), the `OP_*` constants, `spectrum.EFFECTS` (dict[str, int]), `spectrum.header(op, size=0xC0) -> bytes`, `spectrum.request(op, payload=b"") -> bytes`, `spectrum.build_effect(effect_no, effect_type, colors, keycodes, speed=0, direction=0, clockwise=0) -> bytes`, `spectrum.build_effect_packet(profile, effects) -> bytes`, `spectrum.parse_keycodes(response) -> list[int]`

- [ ] **Step 1: Write the failing test**

```python
# test/test_spectrum.py
import pytest
from lib import layout, spectrum


def test_request_is_always_960_bytes_with_correct_header():
    pkt = spectrum.request(spectrum.OP_BRIGHTNESS, bytes([9]))
    assert len(pkt) == spectrum.REPORT_SIZE
    assert pkt[:4] == bytes([0x07, 0xCE, 0xC0, 0x03])
    assert pkt[4] == 9
    assert pkt[5:] == bytes(spectrum.REPORT_SIZE - 5)


def test_build_effect_layout_static_one_colour():
    eff = spectrum.build_effect(1, spectrum.EFFECTS["static"], [(255, 0, 0)], [0x0001, 0x0002])
    assert eff[0] == 1                                   # effect number
    assert eff[1:14] == bytes([0x06, 0x01, 11, 0x02, 0, 0x03, 0, 0x04, 0, 0x05, 0x02, 0x06, 0x00])
    assert eff[14] == 1                                  # colour count
    assert eff[15:18] == bytes([255, 0, 0])
    assert eff[18] == 2                                  # keycode count
    assert eff[19:23] == bytes([0x01, 0x00, 0x02, 0x00])  # little-endian u16


def test_build_effect_uses_colour_mode_1_when_no_colours():
    eff = spectrum.build_effect(1, spectrum.EFFECTS["ripple"], [], [0x0001])
    assert eff[11] == 0x05 and eff[12] == 0x01


def test_build_effect_rejects_unverified_keycodes():
    with pytest.raises(layout.UnknownKeycodeError):
        spectrum.build_effect(1, spectrum.EFFECTS["static"], [(1, 2, 3)], [0x05DD])


def test_build_effect_packet_prefixes_profile_and_fits_report():
    eff = spectrum.build_effect(1, spectrum.EFFECTS["static"], [(1, 2, 3)], layout.ALL_KEYS)
    pkt = spectrum.build_effect_packet(7, [eff])
    assert len(pkt) == spectrum.REPORT_SIZE
    assert pkt[:4] == bytes([0x07, 0xCB, 0xC0, 0x03])
    assert pkt[4:7] == bytes([7, 0x01, 0x01])


def test_build_effect_packet_raises_when_too_large_to_fit():
    eff = spectrum.build_effect(1, spectrum.EFFECTS["static"], [(1, 2, 3)], layout.ALL_KEYS)
    with pytest.raises(ValueError, match="exceeds"):
        spectrum.build_effect_packet(7, [eff] * 8)


def test_parse_keycodes_reads_the_captured_device_response():
    raw = open("docs/superpowers/specs/fixture-effect-readback.bin", "rb").read()
    codes = spectrum.parse_keycodes(raw)
    assert len(codes) == 101
    assert codes[0] == 0x0001
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest test/test_spectrum.py -v`
Expected: FAIL with `ImportError: cannot import name 'spectrum'`

- [ ] **Step 3: Write minimal implementation**

```python
# lib/spectrum.py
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
    return (header(op) + payload).ljust(REPORT_SIZE, b"\x00")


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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest test/ -v`
Expected: 13 passed

- [ ] **Step 5: Commit**

```bash
git add lib/spectrum.py test/test_spectrum.py
git commit -m "feat: Spectrum protocol packet building"
```

---

### Task 3: Device I/O behind an injectable seam

**Files:**
- Modify: `lib/spectrum.py` (append)
- Create: `test/test_device.py`

**Interfaces:**
- Consumes: `spectrum.request`, `spectrum.build_effect_packet`, `spectrum.parse_keycodes`, `layout.VENDOR_ID`, `layout.PRODUCT_ID`
- Produces: `spectrum.DeviceNotFound`, `spectrum.HidIo` (real ioctl backend), `spectrum.Device(io, sleep=time.sleep)` with methods `set_feature(data)`, `get_feature()`, `query(op, payload=b"")`, `read_effect()`, `current_profile()`, `select_profile(n)`, `set_brightness(n)`, `write_effects(profile, effects)`, and `spectrum.find_device_path() -> str | None`

- [ ] **Step 1: Write the failing test**

`FakeIo` lives in `test/conftest.py` so Task 7 can reuse it. Do not create a `test/__init__.py` — a package named `test` shadows a stdlib module.

```python
# test/conftest.py
import pytest
from lib import spectrum


class FakeIo:
    """Records writes; replays a queued response for each read."""

    def __init__(self, responses=None):
        self.writes = []
        self.responses = list(responses or [])

    def set_feature(self, data):
        assert len(data) == spectrum.REPORT_SIZE
        self.writes.append(bytes(data))

    def get_feature(self):
        return self.responses.pop(0) if self.responses else bytes(spectrum.REPORT_SIZE)


@pytest.fixture
def fake_io():
    return FakeIo
```

```python
# test/test_device.py
import pytest
from lib import layout, spectrum
from conftest import FakeIo


def make_device(responses=None):
    slept = []
    dev = spectrum.Device(FakeIo(responses), sleep=slept.append)
    return dev, slept


def test_select_profile_writes_0xc8_then_sleeps_200ms():
    dev, slept = make_device()
    dev.select_profile(7)
    assert dev.io.writes[0][:5] == bytes([0x07, 0xC8, 0xC0, 0x03, 7])
    assert slept == [0.2]


def test_write_effects_selects_the_profile_before_writing():
    dev, _ = make_device()
    eff = spectrum.build_effect(1, spectrum.EFFECTS["static"], [(1, 2, 3)], [0x0001])
    dev.write_effects(7, [eff])
    assert dev.io.writes[0][1] == spectrum.OP_PROFILE_CHANGE
    assert dev.io.writes[1][1] == spectrum.OP_EFFECT_CHANGE
    assert dev.io.writes[1][4] == 7


def test_write_effects_refuses_a_profile_outside_1_to_7():
    dev, _ = make_device()
    eff = spectrum.build_effect(1, spectrum.EFFECTS["static"], [(1, 2, 3)], [0x0001])
    with pytest.raises(ValueError, match="profile"):
        dev.write_effects(9, [eff])


def test_set_brightness_clamps_to_0_9():
    dev, _ = make_device()
    dev.set_brightness(42)
    assert dev.io.writes[0][4] == 9
    dev.set_brightness(-3)
    assert dev.io.writes[1][4] == 0


def test_read_effect_returns_the_device_response():
    raw = open("docs/superpowers/specs/fixture-effect-readback.bin", "rb").read()
    dev, _ = make_device([raw])
    assert spectrum.parse_keycodes(dev.read_effect())[0] == 0x0001


def test_current_profile_reads_byte_4_of_the_0xca_response():
    resp = bytes([0x07, 0xCA, 0x01, 0x00, 3]) + bytes(spectrum.REPORT_SIZE - 5)
    dev, _ = make_device([resp])
    assert dev.current_profile() == 3
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest test/test_device.py -v`
Expected: FAIL with `AttributeError: module 'lib.spectrum' has no attribute 'Device'`

- [ ] **Step 3: Write minimal implementation**

Append to `lib/spectrum.py`:

```python
import array
import fcntl
import glob
import os
import time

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
        self.set_feature(request(OP_PROFILE_CHANGE, bytes([profile])))
        # The switch is not synchronous; writing immediately after it was
        # observed landing in the previously selected slot.
        self._sleep(0.2)

    def set_brightness(self, level: int) -> None:
        self.set_feature(request(OP_BRIGHTNESS, bytes([max(0, min(9, level))])))

    def write_effects(self, profile: int, effects) -> None:
        if not MIN_PROFILE <= profile <= MAX_PROFILE:
            raise ValueError(f"profile must be {MIN_PROFILE}-{MAX_PROFILE}, got {profile}")
        packet = build_effect_packet(profile, effects)
        self.select_profile(profile)
        self.set_feature(packet)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest test/ -v`
Expected: 19 passed

- [ ] **Step 5: Commit**

```bash
git add lib/spectrum.py test/test_device.py
git commit -m "feat: device I/O with injectable seam and profile-range guard"
```

---

### Task 4: Theme colour reader

**Files:**
- Create: `lib/theme.py`
- Create: `test/test_theme.py`

**Interfaces:**
- Consumes: nothing
- Produces: `theme.ThemeNotFound`, `theme.V4_PATH`, `theme.V3_PATH`, `theme.colors_path(home=None) -> pathlib.Path`, `theme.load(path=None) -> dict[str, str]`, `theme.rgb(colors, key, fallback=None) -> tuple[int, int, int]`

- [ ] **Step 1: Write the failing test**

```python
# test/test_theme.py
import pytest
from lib import theme

SAMPLE = '''mode = "dark"

accent = "#e68e0d"
muted = "#333333"
background = "#121212"
foreground = "#bebebe"
red = "#D35F5F"
'''


def write_theme(root, relative, body=SAMPLE):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)
    return path


def test_prefers_the_v4_state_path(tmp_path):
    write_theme(tmp_path, ".local/state/omarchy/current/theme/colors.toml")
    write_theme(tmp_path, ".config/omarchy/current/theme/colors.toml")
    assert theme.colors_path(home=tmp_path) == tmp_path / theme.V4_PATH


def test_falls_back_to_the_v3_config_path(tmp_path):
    write_theme(tmp_path, ".config/omarchy/current/theme/colors.toml")
    assert theme.colors_path(home=tmp_path) == tmp_path / theme.V3_PATH


def test_raises_when_no_colors_toml_exists(tmp_path):
    # The v3 directory exists with generated files but no colors.toml —
    # exactly the state Omarchy 4 leaves behind.
    stale = tmp_path / ".config/omarchy/current/theme"
    stale.mkdir(parents=True)
    (stale / "colors.fish").write_text("set -U background '#121212'\n")
    with pytest.raises(theme.ThemeNotFound):
        theme.colors_path(home=tmp_path)


def test_load_parses_colour_keys(tmp_path):
    path = write_theme(tmp_path, ".local/state/omarchy/current/theme/colors.toml")
    colors = theme.load(path)
    assert colors["accent"] == "#e68e0d"
    assert colors["mode"] == "dark"


def test_rgb_converts_hex_to_a_tuple():
    assert theme.rgb({"accent": "#e68e0d"}, "accent") == (230, 142, 13)


def test_rgb_uses_the_fallback_for_a_missing_key():
    assert theme.rgb({}, "muted", fallback=(1, 2, 3)) == (1, 2, 3)


def test_rgb_raises_for_a_missing_key_with_no_fallback():
    with pytest.raises(KeyError):
        theme.rgb({}, "accent")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest test/test_theme.py -v`
Expected: FAIL with `ImportError: cannot import name 'theme'`

- [ ] **Step 3: Write minimal implementation**

```python
# lib/theme.py
"""Reads the active Omarchy theme palette.

Omarchy 4 moved theme state to ~/.local/state/omarchy/. The older
~/.config/omarchy/current/theme/ directory survives on upgraded systems,
populated with generated per-app files but no colors.toml — so the v3 path
must be treated as a fallback that may exist yet be unusable.
"""

import tomllib
from pathlib import Path

V4_PATH = Path(".local/state/omarchy/current/theme/colors.toml")
V3_PATH = Path(".config/omarchy/current/theme/colors.toml")

Color = tuple[int, int, int]


class ThemeNotFound(FileNotFoundError):
    """No colors.toml could be located."""


def colors_path(home: Path | None = None) -> Path:
    root = Path(home) if home else Path.home()
    for candidate in (root / V4_PATH, root / V3_PATH):
        if candidate.is_file():
            return candidate
    raise ThemeNotFound(
        f"no colors.toml at {root / V4_PATH} or {root / V3_PATH}"
    )


def load(path: Path | None = None) -> dict[str, str]:
    target = Path(path) if path else colors_path()
    with open(target, "rb") as handle:
        return tomllib.load(handle)


def rgb(colors: dict[str, str], key: str, fallback: Color | None = None) -> Color:
    value = colors.get(key)
    if value is None:
        if fallback is None:
            raise KeyError(f"theme has no colour named {key!r}")
        return fallback
    text = value.lstrip("#")
    return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest test/ -v`
Expected: 26 passed

- [ ] **Step 5: Commit**

```bash
git add lib/theme.py test/test_theme.py
git commit -m "feat: theme palette reader with v4/v3 path resolution"
```

---

### Task 5: Configuration file

**Files:**
- Create: `lib/config.py`
- Create: `test/test_config.py`

**Interfaces:**
- Consumes: nothing
- Produces: `config.DEFAULTS` (dict), `config.CONFIG_PATH` (Path relative to home), `config.MODES` (tuple), `config.path(home=None) -> Path`, `config.load(home=None) -> dict`, `config.save(values, home=None) -> None`, `config.update(home=None, **changes) -> dict`, `config.InvalidConfig`

- [ ] **Step 1: Write the failing test**

```python
# test/test_config.py
import json
import pytest
from lib import config


def test_load_returns_defaults_when_no_file_exists(tmp_path):
    assert config.load(home=tmp_path) == config.DEFAULTS


def test_defaults_target_profile_7_and_follow_the_theme():
    assert config.DEFAULTS["profile"] == 7
    assert config.DEFAULTS["followTheme"] is True
    assert config.DEFAULTS["mode"] == "accent"
    assert config.DEFAULTS["override"] is None


def test_load_merges_partial_files_over_defaults(tmp_path):
    target = config.path(home=tmp_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"mode": "layered"}))
    loaded = config.load(home=tmp_path)
    assert loaded["mode"] == "layered"
    assert loaded["brightness"] == config.DEFAULTS["brightness"]


def test_update_persists_and_returns_the_merged_config(tmp_path):
    result = config.update(home=tmp_path, mode="effect", brightness=4)
    assert result["mode"] == "effect"
    assert config.load(home=tmp_path)["brightness"] == 4


def test_update_rejects_an_unknown_mode(tmp_path):
    with pytest.raises(config.InvalidConfig, match="mode"):
        config.update(home=tmp_path, mode="disco")


def test_update_rejects_a_profile_outside_1_to_7(tmp_path):
    with pytest.raises(config.InvalidConfig, match="profile"):
        config.update(home=tmp_path, profile=9)


def test_update_rejects_a_malformed_override_colour(tmp_path):
    with pytest.raises(config.InvalidConfig, match="override"):
        config.update(home=tmp_path, override="blue")


def test_update_accepts_a_hex_override_and_clearing_it(tmp_path):
    assert config.update(home=tmp_path, override="#ff0000")["override"] == "#ff0000"
    assert config.update(home=tmp_path, override=None)["override"] is None


def test_load_falls_back_to_defaults_on_corrupt_json(tmp_path):
    target = config.path(home=tmp_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("{not json")
    assert config.load(home=tmp_path) == config.DEFAULTS
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest test/test_config.py -v`
Expected: FAIL with `ImportError: cannot import name 'config'`

- [ ] **Step 3: Write minimal implementation**

```python
# lib/config.py
"""Plugin configuration.

Stored outside shell.json because the post-boot hook must read it before the
Quickshell process exists.
"""

import json
import re
from pathlib import Path

CONFIG_PATH = Path(".config/omarchy/legion-rgb.json")

MODES = ("accent", "layered", "palette", "effect")

DEFAULTS = {
    "enabled": True,
    "followTheme": True,
    "mode": "accent",
    "effect": "color-pulse",
    "speed": 2,
    "brightness": 9,
    "override": None,
    "profile": 7,
}

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


class InvalidConfig(ValueError):
    """A configuration value is out of range or malformed."""


def path(home: Path | None = None) -> Path:
    return (Path(home) if home else Path.home()) / CONFIG_PATH


def load(home: Path | None = None) -> dict:
    target = path(home)
    values = dict(DEFAULTS)
    try:
        stored = json.loads(target.read_text())
    except (OSError, json.JSONDecodeError):
        return values
    if isinstance(stored, dict):
        values.update({k: v for k, v in stored.items() if k in DEFAULTS})
    return values


def save(values: dict, home: Path | None = None) -> None:
    target = path(home)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(values, indent=2) + "\n")


def validate(values: dict) -> dict:
    from . import spectrum

    if values["mode"] not in MODES:
        raise InvalidConfig(f"mode must be one of {', '.join(MODES)}")
    if values["effect"] not in spectrum.ANIMATED_EFFECTS:
        raise InvalidConfig(
            f"effect must be one of {', '.join(spectrum.ANIMATED_EFFECTS)}"
        )
    if not 1 <= values["profile"] <= 7:
        raise InvalidConfig("profile must be 1-7")
    if not 0 <= values["brightness"] <= 9:
        raise InvalidConfig("brightness must be 0-9")
    if not 0 <= values["speed"] <= 4:
        raise InvalidConfig("speed must be 0-4")
    override = values["override"]
    if override is not None and not _HEX.match(str(override)):
        raise InvalidConfig("override must be #rrggbb or null")
    return values


def update(home: Path | None = None, **changes) -> dict:
    values = load(home)
    unknown = set(changes) - set(DEFAULTS)
    if unknown:
        raise InvalidConfig(f"unknown setting(s): {', '.join(sorted(unknown))}")
    values.update(changes)
    validate(values)
    save(values, home)
    return values
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest test/ -v`
Expected: 35 passed

- [ ] **Step 5: Commit**

```bash
git add lib/config.py test/test_config.py
git commit -m "feat: plugin configuration with validation"
```

---

### Task 6: Rendering modes to effect blobs

**Files:**
- Create: `lib/render.py`
- Create: `test/test_render.py`

**Interfaces:**
- Consumes: `config.DEFAULTS`, `layout.KEYBOARD_KEYS`, `layout.STRIP_KEYS`, `layout.ALL_KEYS`, `spectrum.build_effect`, `spectrum.EFFECTS`, `theme.rgb`
- Produces: `render.base_color(values, colors) -> Color`, `render.build(values, colors) -> list[bytes]`

Note: `palette` mode is added in Task 10. Until then `render.build` raises `NotImplementedError` for it, and a test asserts that.

- [ ] **Step 1: Write the failing test**

```python
# test/test_render.py
import pytest
from lib import config, layout, render, spectrum

COLORS = {"accent": "#e68e0d", "muted": "#333333", "foreground": "#bebebe"}
ACCENT = (0xE6, 0x8E, 0x0D)
MUTED = (0x33, 0x33, 0x33)


def values(**overrides):
    merged = dict(config.DEFAULTS)
    merged.update(overrides)
    return merged


def keycodes_of(effect):
    return spectrum.parse_keycodes(b"\x07\xcb\xc0\x03" + b"\x00\x00\x00" + effect)


def colors_of(effect):
    count = effect[14]
    return [tuple(effect[15 + 3 * i: 18 + 3 * i]) for i in range(count)]


def test_base_color_is_the_theme_accent_by_default():
    assert render.base_color(values(), COLORS) == ACCENT


def test_base_color_prefers_an_explicit_override():
    assert render.base_color(values(override="#ff0000"), COLORS) == (255, 0, 0)


def test_accent_mode_paints_every_led_one_colour():
    effects = render.build(values(mode="accent"), COLORS)
    assert len(effects) == 1
    assert colors_of(effects[0]) == [ACCENT]
    assert keycodes_of(effects[0]) == layout.ALL_KEYS


def test_layered_mode_splits_keyboard_and_strip():
    effects = render.build(values(mode="layered"), COLORS)
    assert len(effects) == 2
    assert colors_of(effects[0]) == [ACCENT]
    assert keycodes_of(effects[0]) == layout.KEYBOARD_KEYS
    assert colors_of(effects[1]) == [MUTED]
    assert keycodes_of(effects[1]) == layout.STRIP_KEYS


def test_layered_mode_falls_back_when_the_theme_lacks_muted():
    effects = render.build(values(mode="layered"), {"accent": "#e68e0d"})
    assert colors_of(effects[1]) == [render.STRIP_FALLBACK]


def test_effect_mode_uses_the_animated_type_and_speed():
    effects = render.build(values(mode="effect", effect="ripple", speed=3), COLORS)
    assert len(effects) == 1
    assert effects[0][3] == spectrum.EFFECTS["ripple"]
    assert effects[0][5] == 3
    assert keycodes_of(effects[0]) == layout.ALL_KEYS


def test_static_modes_use_the_static_effect_type():
    for mode in ("accent", "layered"):
        assert render.build(values(mode=mode), COLORS)[0][3] == spectrum.EFFECTS["static"]


def test_palette_mode_is_not_implemented_yet():
    with pytest.raises(NotImplementedError):
        render.build(values(mode="palette"), COLORS)


def test_build_rejects_an_unknown_mode():
    with pytest.raises(ValueError, match="mode"):
        render.build(values(mode="disco"), COLORS)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest test/test_render.py -v`
Expected: FAIL with `ImportError: cannot import name 'render'`

- [ ] **Step 3: Write minimal implementation**

```python
# lib/render.py
"""Turns a config plus a theme palette into Spectrum effect blobs."""

from . import layout, spectrum, theme

Color = tuple[int, int, int]

# Used when a theme omits `muted` — dim neutral rather than an invented hue.
STRIP_FALLBACK: Color = (0x33, 0x33, 0x33)


def base_color(values: dict, colors: dict) -> Color:
    """The colour a mode paints with: an explicit override, else theme accent."""
    override = values.get("override")
    if override:
        text = str(override).lstrip("#")
        return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))
    return theme.rgb(colors, "accent", fallback=(255, 255, 255))


def build(values: dict, colors: dict) -> list[bytes]:
    """Build the effect blobs for the configured mode."""
    mode = values["mode"]
    primary = base_color(values, colors)

    if mode == "accent":
        return [
            spectrum.build_effect(
                1, spectrum.EFFECTS["static"], [primary], layout.ALL_KEYS
            )
        ]

    if mode == "layered":
        strip = theme.rgb(colors, "muted", fallback=STRIP_FALLBACK)
        return [
            spectrum.build_effect(
                1, spectrum.EFFECTS["static"], [primary], layout.KEYBOARD_KEYS
            ),
            spectrum.build_effect(
                2, spectrum.EFFECTS["static"], [strip], layout.STRIP_KEYS
            ),
        ]

    if mode == "effect":
        return [
            spectrum.build_effect(
                1,
                spectrum.EFFECTS[values["effect"]],
                [primary],
                layout.ALL_KEYS,
                speed=values["speed"],
            )
        ]

    if mode == "palette":
        raise NotImplementedError("palette mode arrives with the key-region map")

    raise ValueError(f"unknown mode {mode!r}")
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest test/ -v`
Expected: 44 passed

- [ ] **Step 5: Commit**

```bash
git add lib/render.py test/test_render.py
git commit -m "feat: accent, layered and effect render modes"
```

---

### Task 7: CLI

**Files:**
- Create: `bin/omarchy-legion-rgb`
- Create: `lib/cli.py`
- Create: `test/test_cli.py`

**Interfaces:**
- Consumes: `config.load`, `config.update`, `config.MODES`, `render.build`, `spectrum.Device`, `spectrum.HidIo`, `spectrum.DeviceNotFound`, `spectrum.ANIMATED_EFFECTS`, `theme.load`, `theme.ThemeNotFound`
- Produces: `cli.main(argv, home=None, device_factory=None) -> int`, `cli.apply(values, colors, device) -> None`

- [ ] **Step 1: Write the failing test**

```python
# test/test_cli.py
import json
import pytest
from lib import cli, config, spectrum
from conftest import FakeIo

THEME = '''mode = "dark"
accent = "#e68e0d"
muted = "#333333"
'''


@pytest.fixture
def home(tmp_path):
    theme_file = tmp_path / ".local/state/omarchy/current/theme/colors.toml"
    theme_file.parent.mkdir(parents=True)
    theme_file.write_text(THEME)
    return tmp_path


@pytest.fixture
def recorder():
    io = FakeIo()
    return io, lambda: spectrum.Device(io, sleep=lambda _: None)


def test_mode_subcommand_persists_the_choice(home, recorder):
    io, factory = recorder
    assert cli.main(["mode", "layered"], home=home, device_factory=factory) == 0
    assert config.load(home=home)["mode"] == "layered"


def test_mode_subcommand_rejects_an_unknown_mode(home, recorder, capsys):
    io, factory = recorder
    assert cli.main(["mode", "disco"], home=home, device_factory=factory) == 2
    assert "disco" in capsys.readouterr().err


def test_apply_writes_to_the_configured_profile_only(home, recorder):
    io, factory = recorder
    cli.main(["apply"], home=home, device_factory=factory)
    effect_writes = [w for w in io.writes if w[1] == spectrum.OP_EFFECT_CHANGE]
    assert len(effect_writes) == 1
    assert effect_writes[0][4] == 7


def test_apply_is_a_no_op_when_disabled(home, recorder):
    io, factory = recorder
    config.update(home=home, enabled=False)
    cli.main(["apply"], home=home, device_factory=factory)
    assert io.writes == []


def test_color_subcommand_sets_and_clears_the_override(home, recorder):
    io, factory = recorder
    cli.main(["color", "#ff0000"], home=home, device_factory=factory)
    assert config.load(home=home)["override"] == "#ff0000"
    cli.main(["color", "clear"], home=home, device_factory=factory)
    assert config.load(home=home)["override"] is None


def test_brightness_subcommand_applies_immediately(home, recorder):
    io, factory = recorder
    cli.main(["brightness", "4"], home=home, device_factory=factory)
    assert config.load(home=home)["brightness"] == 4
    assert any(w[1] == spectrum.OP_BRIGHTNESS and w[4] == 4 for w in io.writes)


def test_status_prints_json(home, recorder, capsys):
    io, factory = recorder
    assert cli.main(["status"], home=home, device_factory=factory) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["mode"] == "accent"
    assert printed["accent"] == "#e68e0d"


def test_missing_device_exits_3_with_a_helpful_message(home, capsys):
    def explode():
        raise spectrum.DeviceNotFound("no controller found")

    assert cli.main(["apply"], home=home, device_factory=explode) == 3
    assert "install-udev" in capsys.readouterr().err
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest test/test_cli.py -v`
Expected: FAIL with `ImportError: cannot import name 'cli'`

- [ ] **Step 3: Write minimal implementation**

```python
# lib/cli.py
"""Command line interface. QML and hooks call this; nothing else talks to the device."""

import argparse
import json
import sys
from contextlib import contextmanager

from . import config, render, spectrum, theme

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_NO_DEVICE = 3


@contextmanager
def _default_device():
    with spectrum.HidIo() as io:
        yield spectrum.Device(io)


def apply(values: dict, colors: dict, device) -> None:
    """Push the configured mode to the hardware."""
    device.set_brightness(values["brightness"])
    device.write_effects(values["profile"], render.build(values, colors))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="omarchy-legion-rgb")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("apply", help="write the current config to the hardware")
    sub.add_parser("status", help="print resolved config and theme as JSON")
    sub.add_parser("install-udev", help="install the hidraw access rule")

    mode = sub.add_parser("mode", help="set the mapping mode")
    mode.add_argument("value", choices=config.MODES)

    color = sub.add_parser("color", help="set or clear the manual override")
    color.add_argument("value", help="#rrggbb, or 'clear'")

    brightness = sub.add_parser("brightness", help="set brightness 0-9")
    brightness.add_argument("value", type=int)

    effect = sub.add_parser("effect", help="set the animated effect")
    effect.add_argument("value", choices=spectrum.ANIMATED_EFFECTS)
    effect.add_argument("speed", nargs="?", type=int, default=None)

    return parser


def main(argv=None, home=None, device_factory=None) -> int:
    parser = _parser()
    try:
        args = parser.parse_args(argv if argv is not None else sys.argv[1:])
    except SystemExit as exc:
        return int(exc.code or EXIT_USAGE)

    if args.command == "install-udev":
        from . import udev

        return udev.install()

    changes = {}
    if args.command == "mode":
        changes["mode"] = args.value
    elif args.command == "color":
        changes["override"] = None if args.value == "clear" else args.value
    elif args.command == "brightness":
        changes["brightness"] = args.value
    elif args.command == "effect":
        changes["effect"] = args.value
        if args.speed is not None:
            changes["speed"] = args.speed

    try:
        values = config.update(home=home, **changes) if changes else config.load(home=home)
    except config.InvalidConfig as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_USAGE

    try:
        colors = theme.load(theme.colors_path(home=home))
    except theme.ThemeNotFound as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_USAGE

    if args.command == "status":
        print(json.dumps({**values, "accent": colors.get("accent")}, indent=2))
        return EXIT_OK

    if not values["enabled"]:
        return EXIT_OK

    factory = device_factory or _default_device
    try:
        result = factory()
        if hasattr(result, "__enter__"):
            with result as device:
                apply(values, colors, device)
        else:
            apply(values, colors, result)
    except spectrum.DeviceNotFound as exc:
        print(
            f"{exc}\nIf the controller is present, run: omarchy-legion-rgb install-udev",
            file=sys.stderr,
        )
        return EXIT_NO_DEVICE
    return EXIT_OK
```

```bash
# bin/omarchy-legion-rgb
#!/usr/bin/env python3

# omarchy:summary=Control the Legion Spectrum keyboard and front strip lighting
# omarchy:group=legion-rgb

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `chmod +x bin/omarchy-legion-rgb && python -m pytest test/ -v`
Expected: 52 passed

- [ ] **Step 5: Commit**

```bash
git add bin/omarchy-legion-rgb lib/cli.py test/test_cli.py
git commit -m "feat: CLI with apply, mode, color, brightness, effect and status"
```

---

### Task 8: udev rule and installer

**Files:**
- Create: `udev/99-legion-spectrum.rules`
- Create: `lib/udev.py`
- Create: `test/test_udev.py`

**Interfaces:**
- Consumes: `layout.VENDOR_ID`, `layout.PRODUCT_ID`
- Produces: `udev.RULE_NAME` (str), `udev.RULES_DIR` (Path), `udev.rule_text() -> str`, `udev.install(runner=subprocess.run, source=None, target_dir=None) -> int`

- [ ] **Step 1: Write the failing test**

```python
# test/test_udev.py
from pathlib import Path
from lib import udev


class FakeRunner:
    def __init__(self):
        self.calls = []

    def __call__(self, cmd, **kwargs):
        self.calls.append(cmd)

        class Result:
            returncode = 0

        return Result()


def test_rule_matches_the_target_device():
    text = udev.rule_text()
    assert 'ATTRS{idVendor}=="048d"' in text
    assert 'ATTRS{idProduct}=="c988"' in text
    assert 'TAG+="uaccess"' in text
    assert 'GROUP="input"' in text


def test_shipped_rule_file_matches_generated_text():
    shipped = Path("udev") / udev.RULE_NAME
    assert shipped.read_text().strip().endswith(udev.rule_text().strip())


def test_install_copies_the_rule_and_reloads_udev(tmp_path):
    runner = FakeRunner()
    source = tmp_path / "src.rules"
    source.write_text(udev.rule_text())
    assert udev.install(runner=runner, source=source, target_dir=tmp_path / "rules.d") == 0
    commands = [" ".join(c) for c in runner.calls]
    assert any("install" in c for c in commands)
    assert any("udevadm control --reload-rules" in c for c in commands)
    assert any("udevadm trigger" in c for c in commands)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest test/test_udev.py -v`
Expected: FAIL with `ImportError: cannot import name 'udev'`

- [ ] **Step 3: Write minimal implementation**

```
# udev/99-legion-spectrum.rules
# Lenovo Legion Spectrum keyboard controller (ITE 8258).
# Grants the locally logged-in user access to the vendor HID interface.
KERNEL=="hidraw*", ATTRS{idVendor}=="048d", ATTRS{idProduct}=="c988", MODE="0660", GROUP="input", TAG+="uaccess"
```

```python
# lib/udev.py
"""Installs the hidraw access rule.

Uses sudo, not pkexec: this is invoked from an interactive terminal where a
password prompt is appropriate.
"""

import subprocess
from pathlib import Path

from . import layout

RULE_NAME = "99-legion-spectrum.rules"
RULES_DIR = Path("/etc/udev/rules.d")


def rule_text() -> str:
    return (
        f'KERNEL=="hidraw*", ATTRS{{idVendor}}=="{layout.VENDOR_ID:04x}", '
        f'ATTRS{{idProduct}}=="{layout.PRODUCT_ID:04x}", '
        'MODE="0660", GROUP="input", TAG+="uaccess"\n'
    )


def install(runner=subprocess.run, source: Path | None = None, target_dir: Path | None = None) -> int:
    src = Path(source) if source else Path(__file__).resolve().parent.parent / "udev" / RULE_NAME
    dest_dir = Path(target_dir) if target_dir else RULES_DIR
    steps = [
        ["sudo", "install", "-m644", str(src), str(dest_dir / RULE_NAME)],
        ["sudo", "udevadm", "control", "--reload-rules"],
        ["sudo", "udevadm", "trigger", "-s", "hidraw"],
    ]
    for step in steps:
        result = runner(step)
        if result.returncode != 0:
            return result.returncode
    return 0
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest test/ -v`
Expected: 55 passed

- [ ] **Step 5: Commit**

```bash
git add udev/99-legion-spectrum.rules lib/udev.py test/test_udev.py
git commit -m "feat: shipped udev rule and installer"
```

---

### Task 9: Theme and boot hooks

**Files:**
- Create: `hooks/theme-set`
- Create: `hooks/post-boot`
- Create: `bin/omarchy-legion-rgb-install-hooks`
- Create: `test/test_hooks.sh`

**Interfaces:**
- Consumes: `bin/omarchy-legion-rgb apply`
- Produces: two executable hook scripts and an idempotent installer

- [ ] **Step 1: Write the failing test**

```bash
# test/test_hooks.sh
#!/usr/bin/env bash
# Verifies the hook scripts are self-locating, executable, and idempotent.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
fail() { echo "FAIL: $1" >&2; exit 1; }

[[ -x "$ROOT/hooks/theme-set" ]] || fail "hooks/theme-set is not executable"
[[ -x "$ROOT/hooks/post-boot" ]] || fail "hooks/post-boot is not executable"
[[ -x "$ROOT/bin/omarchy-legion-rgb-install-hooks" ]] || fail "installer is not executable"

bash -n "$ROOT/hooks/theme-set" || fail "theme-set has a syntax error"
bash -n "$ROOT/hooks/post-boot" || fail "post-boot has a syntax error"

# A hook must never abort the whole hook chain when the device is absent.
grep -q '|| true' "$ROOT/hooks/theme-set" || fail "theme-set must not fail the hook chain"
grep -q '|| true' "$ROOT/hooks/post-boot" || fail "post-boot must not fail the hook chain"

# Installing twice must leave exactly one copy.
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
HOME="$TMP" "$ROOT/bin/omarchy-legion-rgb-install-hooks" >/dev/null
HOME="$TMP" "$ROOT/bin/omarchy-legion-rgb-install-hooks" >/dev/null
count=$(find "$TMP/.config/omarchy/hooks/theme-set.d" -name '*legion-rgb*' | wc -l)
[[ "$count" == "1" ]] || fail "expected 1 installed theme hook, found $count"

echo "PASS"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `chmod +x test/test_hooks.sh && ./test/test_hooks.sh`
Expected: FAIL with "hooks/theme-set is not executable"

- [ ] **Step 3: Write minimal implementation**

```bash
# hooks/theme-set
#!/bin/bash
# Re-applies Legion keyboard lighting when the Omarchy theme changes.
# Must never abort the hook chain — lighting is cosmetic.

PLUGIN_DIR="$HOME/.config/omarchy/plugins/sam.legion-rgb"
[[ -x "$PLUGIN_DIR/bin/omarchy-legion-rgb" ]] || exit 0

followed=$("$PLUGIN_DIR/bin/omarchy-legion-rgb" status 2>/dev/null \
  | grep -o '"followTheme": *[a-z]*' | grep -o '[a-z]*$')
[[ "$followed" == "true" ]] || exit 0

"$PLUGIN_DIR/bin/omarchy-legion-rgb" apply >/dev/null 2>&1 || true
exit 0
```

```bash
# hooks/post-boot
#!/bin/bash
# Re-asserts profile, brightness and effect after the desktop starts.
# Must never abort the hook chain — lighting is cosmetic.

PLUGIN_DIR="$HOME/.config/omarchy/plugins/sam.legion-rgb"
[[ -x "$PLUGIN_DIR/bin/omarchy-legion-rgb" ]] || exit 0

"$PLUGIN_DIR/bin/omarchy-legion-rgb" apply >/dev/null 2>&1 || true
exit 0
```

```bash
# bin/omarchy-legion-rgb-install-hooks
#!/bin/bash
# omarchy:summary=Install or remove the Legion RGB theme and boot hooks
# omarchy:group=legion-rgb
#
# Idempotent: reinstalling overwrites the single copy rather than adding one.

set -euo pipefail

SRC="$(cd "$(dirname "$0")/.." && pwd)/hooks"
HOOKS="$HOME/.config/omarchy/hooks"
NAME="50-legion-rgb.sh"

usage() { echo "Usage: omarchy-legion-rgb-install-hooks [--remove]"; }

case "${1:-}" in
  -h|--help) usage; exit 0 ;;
  --remove|--uninstall)
    rm -f "$HOOKS/theme-set.d/$NAME" "$HOOKS/post-boot.d/$NAME"
    echo "Removed Legion RGB hooks."
    exit 0
    ;;
esac

for event in theme-set post-boot; do
  mkdir -p "$HOOKS/$event.d"
  install -m755 "$SRC/$event" "$HOOKS/$event.d/$NAME"
done

echo "Installed Legion RGB hooks into $HOOKS/{theme-set,post-boot}.d/$NAME"
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `chmod +x hooks/theme-set hooks/post-boot bin/omarchy-legion-rgb-install-hooks && ./test/test_hooks.sh && python -m pytest test/ -v`
Expected: `PASS`, then 55 passed

- [ ] **Step 5: Commit**

```bash
git add hooks bin/omarchy-legion-rgb-install-hooks test/test_hooks.sh
git commit -m "feat: theme-set and post-boot hooks with idempotent installer"
```

---

### Task 10: Physical key map and palette mode

This is the task the spec flags as uncertain. `0xC5` returned stale buffers for rows 2–7 during the spike. Step 1 establishes whether a reliable map is obtainable; the outcome selects the implementation, and **both branches ship a working `palette` mode**.

**Files:**
- Create: `tools/probe-keymap.py`
- Modify: `lib/layout.py` (append regions)
- Modify: `lib/render.py` (palette branch)
- Modify: `test/test_layout.py`, `test/test_render.py`

**Interfaces:**
- Consumes: `spectrum.Device`, `spectrum.OP_KEY_PAGE`, `spectrum.OP_KEY_COUNT`, `layout.KEYBOARD_KEYS`
- Produces: `layout.REGIONS` (dict[str, list[int]]), `layout.REGION_ORDER` (tuple[str, ...])

- [ ] **Step 1: Probe the hardware for a reliable row map**

Write `tools/probe-keymap.py`, which requests each row with a settling delay and repeats each request twice, accepting a row only when two consecutive reads agree:

```python
#!/usr/bin/env python3
"""Probe the 0xC5 row map. Prints a REGIONS table if the map is stable."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib import spectrum  # noqa: E402


def read_row(device, row):
    device.set_feature(spectrum.request(spectrum.OP_KEY_PAGE, bytes([row])))
    time.sleep(0.15)
    return device.get_feature()


def parse_row(response):
    out = []
    off = 6
    for _ in range(20):
        code = response[off + 1] | (response[off + 2] << 8)
        if code:
            out.append(code)
        off += 3
    return out


def main():
    with spectrum.HidIo() as io:
        device = spectrum.Device(io)
        dims = device.query(spectrum.OP_KEY_COUNT, bytes([0x07]))
        rows, cols = dims[5], dims[6]
        print(f"matrix: {rows} rows x {cols} cols")
        stable = {}
        for row in range(rows):
            first = parse_row(read_row(device, row))
            second = parse_row(read_row(device, row))
            agrees = first == second
            print(f"row {row}: {len(first):>2} keys  stable={agrees}  "
                  + " ".join(f"{c:04x}" for c in first))
            if agrees:
                stable[row] = first
        print(f"\nstable rows: {sorted(stable)} of {rows}")
        if len(stable) == rows:
            print("RESULT: reliable map — use row-based regions")
        else:
            print("RESULT: unreliable — use the keycode-band fallback")


if __name__ == "__main__":
    main()
```

Run: `python tools/probe-keymap.py`

Record the result. If every row is stable and the rows are distinct, take branch A in Step 3. Otherwise take branch B.

- [ ] **Step 2: Write the failing test**

Add to `test/test_layout.py`:

```python
def test_regions_partition_the_keyboard_exactly_once():
    seen = []
    for name in layout.REGION_ORDER:
        seen.extend(layout.REGIONS[name])
    assert sorted(seen) == sorted(layout.KEYBOARD_KEYS)
    assert len(seen) == len(set(seen))


def test_every_region_is_non_empty_and_verified():
    for name in layout.REGION_ORDER:
        assert layout.REGIONS[name], f"region {name} is empty"
        layout.validate(layout.REGIONS[name])
```

Add to `test/test_render.py`:

```python
def test_palette_mode_emits_one_effect_per_region_plus_the_strip():
    effects = render.build(values(mode="palette"), COLORS)
    assert len(effects) == len(layout.REGION_ORDER) + 1
    assert keycodes_of(effects[-1]) == layout.STRIP_KEYS


def test_palette_mode_covers_every_keyboard_key():
    effects = render.build(values(mode="palette"), COLORS)
    painted = []
    for effect in effects[:-1]:
        painted.extend(keycodes_of(effect))
    assert sorted(painted) == sorted(layout.KEYBOARD_KEYS)


def test_palette_mode_falls_back_for_theme_colours_it_lacks():
    effects = render.build(values(mode="palette"), {"accent": "#e68e0d"})
    assert len(effects) == len(layout.REGION_ORDER) + 1
```

Delete `test_palette_mode_is_not_implemented_yet`.

- [ ] **Step 3: Run tests to verify they fail**

Run: `python -m pytest test/ -v`
Expected: FAIL with `AttributeError: module 'lib.layout' has no attribute 'REGIONS'`

- [ ] **Step 4: Write the implementation**

**Branch A — the probe reported a reliable map.** Append to `lib/layout.py`, replacing the row lists with the probe's actual output:

```python
# Physical rows, read from the controller via 0xC5. Row 0 is the function row.
_ROWS = [
    # <paste each stable row from tools/probe-keymap.py here>
]

REGION_ORDER = ("function", "number", "upper", "home", "lower", "modifier")

REGIONS = {
    "function": _ROWS[0],
    "number": _ROWS[1],
    "upper": _ROWS[2],
    "home": _ROWS[3],
    "lower": _ROWS[4],
    "modifier": [k for row in _ROWS[5:] for k in row],
}
```

**Branch B — the probe reported unreliable.** Append to `lib/layout.py` instead. The bands below are derived from the keycode ordering, which runs roughly row-major:

```python
# The 0xC5 row map proved unreliable on this controller, so regions are cut
# from keycode bands. Keycodes run roughly row-major, so these approximate
# physical rows without depending on a matrix read.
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
```

Either branch then gets the same `render.py` change — replace the `palette` branch:

```python
    if mode == "palette":
        # One named theme colour per region, cycling if the theme has fewer
        # colours than regions. The strip takes the primary colour.
        names = ("red", "yellow", "green", "cyan", "blue", "magenta")
        effects = []
        for index, region in enumerate(layout.REGION_ORDER):
            color = theme.rgb(colors, names[index % len(names)], fallback=primary)
            effects.append(
                spectrum.build_effect(
                    index + 1,
                    spectrum.EFFECTS["static"],
                    [color],
                    layout.REGIONS[region],
                )
            )
        effects.append(
            spectrum.build_effect(
                len(effects) + 1,
                spectrum.EFFECTS["static"],
                [primary],
                layout.STRIP_KEYS,
            )
        )
        return effects
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest test/ -v`
Expected: all tests pass, including the region-partition assertions

If `build_effect_packet` raises "exceeds the 960-byte report", reduce `REGION_ORDER` to four regions by merging `lower` and `modifier` into `home`, and rerun. Seven effects over 107 keycodes fits; the guard exists because it is close.

- [ ] **Step 6: Verify on hardware**

Run: `./bin/omarchy-legion-rgb mode palette && ./bin/omarchy-legion-rgb apply`
Expected: distinct colour bands across the keyboard, strip in the accent colour. Confirm visually that no colour bleeds outside the keyboard.

- [ ] **Step 7: Commit**

```bash
git add tools/probe-keymap.py lib/layout.py lib/render.py test/test_layout.py test/test_render.py
git commit -m "feat: key regions and palette mode"
```

---

### Task 11: Plugin manifest and menu picker

**Files:**
- Create: `manifest.json`
- Create: `LegionRgb.qml`
- Create: `bin/omarchy-legion-rgb-menu-install`
- Create: `bin/omarchy-legion-rgb-menu-entry`
- Create: `test/test_manifest.py`

**Interfaces:**
- Consumes: `bin/omarchy-legion-rgb`
- Produces: plugin id `sam.legion-rgb` with `overlay` and `barWidget` entry points

- [ ] **Step 1: Write the failing test**

```python
# test/test_manifest.py
import json
from pathlib import Path


def manifest():
    return json.loads(Path("manifest.json").read_text())


def test_declares_both_entry_points():
    data = manifest()
    assert data["id"] == "sam.legion-rgb"
    assert set(data["kinds"]) == {"overlay", "bar-widget"}
    assert data["entryPoints"]["overlay"] == "LegionRgb.qml"
    assert data["entryPoints"]["barWidget"] == "LegionRgbWidget.qml"


def test_entry_point_files_exist():
    for name in manifest()["entryPoints"].values():
        assert Path(name).is_file(), f"{name} is missing"


def test_bar_widget_schema_covers_the_configurable_settings():
    keys = {field["key"] for field in manifest()["barWidget"]["schema"]}
    assert {"mode", "brightness", "effect", "speed", "followTheme"} <= keys


def test_bar_widget_defaults_match_the_config_defaults():
    from lib import config

    defaults = manifest()["barWidget"]["defaults"]
    for key, value in defaults.items():
        assert config.DEFAULTS[key] == value
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest test/test_manifest.py -v`
Expected: FAIL with `FileNotFoundError: manifest.json`

- [ ] **Step 3: Write minimal implementation**

```json
{
  "schemaVersion": 1,
  "id": "sam.legion-rgb",
  "name": "Legion RGB",
  "version": "1.0.0",
  "author": "sam",
  "license": "MIT",
  "description": "Theme-following keyboard and front-strip lighting for Legion laptops",
  "kinds": ["overlay", "bar-widget"],
  "keepLoaded": true,
  "entryPoints": {
    "overlay": "LegionRgb.qml",
    "barWidget": "LegionRgbWidget.qml"
  },
  "barWidget": {
    "displayName": "Legion RGB",
    "description": "Keyboard lighting mode and brightness, following the active theme.",
    "category": "System",
    "allowMultiple": false,
    "defaults": {
      "mode": "accent",
      "brightness": 9,
      "effect": "color-pulse",
      "speed": 2,
      "followTheme": true
    },
    "schema": [
      { "key": "mode", "type": "enum", "label": "Mapping mode", "options": ["accent", "layered", "palette", "effect"], "defaultValue": "accent" },
      { "key": "brightness", "type": "integer", "label": "Brightness", "min": 0, "max": 9, "step": 1, "defaultValue": 9 },
      { "key": "effect", "type": "enum", "label": "Animated effect", "options": ["color-pulse", "color-wave", "smooth", "rain", "ripple", "rainbow-wave"], "defaultValue": "color-pulse" },
      { "key": "speed", "type": "integer", "label": "Effect speed", "min": 0, "max": 4, "step": 1, "defaultValue": 2 },
      { "key": "followTheme", "type": "boolean", "label": "Follow the Omarchy theme", "defaultValue": true }
    ]
  }
}
```

Create `LegionRgb.qml` modelled on `~/.config/omarchy/plugins/taxin.cursor-style/CursorStyle.qml`. Read that file first and mirror its structure: an `Item` root with `manifest.__sourceDir`-based tool resolution, a `PanelWindow` with a filtered list, keyboard navigation, and `Color.menu.*` tokens for styling.

```qml
import Quickshell
import Quickshell.Io
import QtQuick
import qs.Commons
import qs.Ui

Item {
  id: root

  property var manifest: null
  property bool opened: false
  property string currentMode: "accent"

  readonly property string pluginBin: (root.manifest && root.manifest.__sourceDir)
    ? root.manifest.__sourceDir.replace(/\/$/, "") + "/bin"
    : ""

  readonly property var modes: [
    { key: "accent",  label: "Accent",  detail: "Everything in the theme accent" },
    { key: "layered", label: "Layered", detail: "Keys accent, strip muted" },
    { key: "palette", label: "Palette", detail: "Theme colours across key regions" },
    { key: "effect",  label: "Effect",  detail: "Animated, driven by the accent" }
  ]

  function tool(name) {
    return "'" + (root.pluginBin + "/" + name).replace(/'/g, "'\\''") + "'"
  }

  function open(payloadJson) { root.opened = true; statusProc.running = true }
  function close() { root.opened = false }

  Process {
    id: statusProc
    command: ["bash", "-lc", root.tool("omarchy-legion-rgb") + " status"]
    stdout: StdioCollector {
      onStreamFinished: {
        try { root.currentMode = JSON.parse(text).mode } catch (e) {}
      }
    }
  }

  Process {
    id: applyProc
    property string mode: ""
    command: ["bash", "-lc",
      root.tool("omarchy-legion-rgb") + " mode " + applyProc.mode + " && " +
      root.tool("omarchy-legion-rgb") + " apply"]
    onExited: { root.currentMode = applyProc.mode; root.close() }
  }

  function setMode(mode) { applyProc.mode = mode; applyProc.running = true }

  // Panel, list delegate and key handling mirror CursorStyle.qml.
}
```

Create the two menu scripts by copying the structure of
`~/.config/omarchy/plugins/taxin.cursor-style/bin/omarchy-cursor-menu-install`
and `omarchy-cursor-menu-entry`, substituting:

- `PLUGIN_ID='sam.legion-rgb'`
- `ROW_ID='style.legion-rgb'`
- entry script name `omarchy-legion-rgb-menu-entry`
- notification title `Legion RGB`

- [ ] **Step 4: Run tests to verify they pass**

Run: `chmod +x bin/omarchy-legion-rgb-menu-install bin/omarchy-legion-rgb-menu-entry && python -m pytest test/ -v`
Expected: all tests pass

- [ ] **Step 5: Verify the picker loads**

```bash
ln -sfn /home/sam/code/omarchy-legion-rgb ~/.config/omarchy/plugins/sam.legion-rgb
./bin/omarchy-legion-rgb-menu-install
omarchy-shell shell rescanPlugins
```

Expected: the picker opens from Style > Legion RGB, and selecting a mode changes the lighting.

- [ ] **Step 6: Commit**

```bash
git add manifest.json LegionRgb.qml bin/omarchy-legion-rgb-menu-install bin/omarchy-legion-rgb-menu-entry test/test_manifest.py
git commit -m "feat: plugin manifest and menu picker"
```

---

### Task 12: Bar widget

**Files:**
- Create: `LegionRgbWidget.qml`

**Interfaces:**
- Consumes: `manifest.barWidget`, `bin/omarchy-legion-rgb status`
- Produces: a bar indicator that opens the picker on click

- [ ] **Step 1: Write the implementation**

```qml
import Quickshell
import Quickshell.Io
import QtQuick
import qs.Commons
import qs.Ui

Item {
  id: root

  property var manifest: null
  property string mode: "accent"
  property color tint: Color.bar.text

  readonly property string pluginBin: (root.manifest && root.manifest.__sourceDir)
    ? root.manifest.__sourceDir.replace(/\/$/, "") + "/bin"
    : ""

  implicitWidth: label.implicitWidth + Style.spacing.md * 2
  implicitHeight: label.implicitHeight

  Process {
    id: statusProc
    command: ["bash", "-lc",
      "'" + root.pluginBin + "/omarchy-legion-rgb' status"]
    stdout: StdioCollector {
      onStreamFinished: {
        try {
          const parsed = JSON.parse(text)
          root.mode = parsed.mode
          if (parsed.override) root.tint = parsed.override
          else if (parsed.accent) root.tint = parsed.accent
        } catch (e) {}
      }
    }
  }

  Timer {
    interval: 30000
    running: true
    repeat: true
    triggeredOnStart: true
    onTriggered: statusProc.running = true
  }

  Text {
    id: label
    anchors.centerIn: parent
    text: "⌨"                    // keyboard glyph
    color: root.tint
    font.family: Style.font.barFamily
    font.pixelSize: Style.font.body
  }

  MouseArea {
    anchors.fill: parent
    onClicked: Quickshell.execDetached(["omarchy-shell", "shell", "toggle", "sam.legion-rgb"])
  }
}
```

- [ ] **Step 2: Verify it renders**

```bash
omarchy bar move sam.legion-rgb --section right
omarchy-shell shell rescanPlugins
```

Expected: a keyboard glyph appears in the bar tinted to the current lighting colour; clicking it opens the picker.

- [ ] **Step 3: Run the full suite**

Run: `python -m pytest test/ -v && ./test/test_hooks.sh`
Expected: all pass

- [ ] **Step 4: Commit**

```bash
git add LegionRgbWidget.qml
git commit -m "feat: bar widget indicator"
```

---

### Task 13: README and hardware verification

**Files:**
- Create: `README.md`
- Create: `test/hardware-checklist.md`

- [ ] **Step 1: Write the README**

Cover: what it is, the verified hardware (101 keys, 6 strip LEDs, no logo), install (`install-udev`, symlink, `install-hooks`, `menu-install`), CLI reference, the four modes, the slot-7 ownership rule and why it matters, and troubleshooting when `/dev/hidraw0` is not writable.

- [ ] **Step 2: Write the hardware checklist**

```markdown
# Hardware verification

Run after any change to lib/spectrum.py, lib/render.py or lib/layout.py.

- [ ] `./bin/omarchy-legion-rgb mode accent && ./bin/omarchy-legion-rgb apply`
      Keys and strip both show the theme accent.
- [ ] `./bin/omarchy-legion-rgb mode layered && ./bin/omarchy-legion-rgb apply`
      Keys accent, strip dim.
- [ ] `./bin/omarchy-legion-rgb mode palette && ./bin/omarchy-legion-rgb apply`
      Distinct colour bands; nothing bleeds outside the keyboard.
- [ ] `./bin/omarchy-legion-rgb mode effect && ./bin/omarchy-legion-rgb apply`
      Animation runs with no host process involved.
- [ ] `./bin/omarchy-legion-rgb brightness 2` then `9` — visible change both ways.
- [ ] `./bin/omarchy-legion-rgb color '#ff0000'` then `color clear` — override
      applies and reverts to the theme accent.
- [ ] Press Fn+Space through all seven slots. Slots 1-6 still hold their
      original effects; only slot 7 shows the plugin's output.
- [ ] `omarchy theme set catppuccin` — lighting recolours without any manual step.
      Then set the theme back.
- [ ] Reboot. Lighting is restored by the post-boot hook.
- [ ] Suspend and resume. If lighting is lost, add a systemd sleep hook.
```

- [ ] **Step 3: Work the checklist**

Run each item, ticking as you go. Record any failure as an issue before claiming completion.

- [ ] **Step 4: Commit**

```bash
git add README.md test/hardware-checklist.md
git commit -m "docs: README and hardware verification checklist"
```

---

## Self-review notes

**Spec coverage.** Every spec section maps to a task: verified hardware facts → Task 1; protocol → Tasks 2–3; theme source and the v4/v3 path trap → Task 4; config → Task 5; the four modes → Tasks 6 and 10; slot discipline → Task 3 (`write_effects` guard) and Task 5 (default 7); CLI → Task 7; udev → Task 8; lifecycle hooks → Task 9; UI → Tasks 11–12; testing strategy → tests throughout plus Task 13.

**Deliberate ordering.** `palette` is Task 10, after the CLI and hooks, so the plugin is fully usable even if the key map proves unobtainable. Its two branches both ship a working mode.

**Both spec constraints have a guarding test.** Unverified keycodes: `test_build_effect_rejects_unverified_keycodes` and `test_every_region_is_non_empty_and_verified`. Slot discipline: `test_write_effects_refuses_a_profile_outside_1_to_7` and `test_apply_writes_to_the_configured_profile_only`.

**Not covered, by design.** Aurora/audio-reactive effects (`0xA1`, `0xD0`) are declared non-goals; the opcodes are defined in `spectrum.py` but unused. Resume-from-suspend is a checklist item rather than a task because whether it is needed is unknown until tested.
