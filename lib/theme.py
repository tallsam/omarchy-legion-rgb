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


def parse_hex(value: str, label: str) -> Color:
    """Parse a hex color string to RGB tuple, with validation.

    Raises ValueError if the hex string is malformed, naming both the label and value.
    """
    text = value.lstrip("#")
    if len(text) != 6 or not all(c in "0123456789abcdefABCDEF" for c in text):
        raise ValueError(f"theme color {label!r} has malformed hex: {value!r}")
    return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))


def rgb(colors: dict[str, str], key: str, fallback: Color | None = None) -> Color:
    value = colors.get(key)
    if value is None:
        if fallback is None:
            raise KeyError(f"theme has no colour named {key!r}")
        return fallback
    return parse_hex(value, key)


def read_keyboard_rgb(path: Path) -> Color | None:
    """Parse a `keyboard.rgb` file's single hex colour.

    Theme authors may ship this file alongside colors.toml to pick a keyboard
    colour themselves. It is not part of the documented Omarchy theme
    contract, so this never raises: a missing file, an empty or
    whitespace-only file, or malformed contents all degrade to None rather
    than stopping the lighting from working.
    """
    try:
        text = path.read_text().strip()
    except OSError:
        return None
    if not text:
        return None
    try:
        return parse_hex(text, "keyboard.rgb")
    except ValueError:
        return None


def keyboard_rgb(home: Path | None = None) -> Color | None:
    """The theme author's chosen keyboard colour, if the active theme ships one.

    Resolves from the same theme directory `colors_path()` uses (v4 state
    path, falling back to the v3 config path). Returns None rather than
    raising when no theme directory can be resolved at all.
    """
    try:
        theme_dir = colors_path(home=home).parent
    except ThemeNotFound:
        return None
    return read_keyboard_rgb(theme_dir / "keyboard.rgb")
