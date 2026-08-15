"""Plugin configuration.

Stored outside shell.json because the post-boot hook must read it before the
Quickshell process exists.
"""

import json
import re
import shutil
import sys
from pathlib import Path

CONFIG_PATH = Path(".config/omarchy/legion-rgb.json")

MODES = ("accent", "layered", "palette", "effect")

DEFAULTS = {
    "enabled": True,
    "followTheme": True,
    "mode": "accent",
    "effect": "color-pulse",
    "speed": 2,
    "brightness": None,  # None = leave the hardware's own brightness alone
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
    except OSError:
        # Missing file, unreadable file (e.g. permission denied), etc. — all
        # treated the same as "no config yet": fall back to DEFAULTS.
        return values
    except json.JSONDecodeError:
        # Warn but do not modify the file — backup happens in save() if needed
        print(f"Warning: malformed JSON in {target}", file=sys.stderr)
        return values
    if isinstance(stored, dict):
        values.update({k: v for k, v in stored.items() if k in DEFAULTS})
    # A file that parsed but holds bad values (wrong type, out of range) must
    # not silently reach the device or the caller — the caller decides how
    # to report InvalidConfig (cli.py already turns it into a clean exit 2).
    return validate(values)


def save(values: dict, home: Path | None = None) -> None:
    target = path(home)
    target.parent.mkdir(parents=True, exist_ok=True)

    # If target exists and contains invalid JSON, back it up before overwriting
    backup = target.parent / "legion-rgb.json.bak"
    if target.exists() and not backup.exists():
        try:
            json.loads(target.read_text())
        except json.JSONDecodeError:
            # File exists but is malformed — preserve it
            shutil.copy2(target, backup)
        except OSError:
            # File exists but cannot be read (permission denied, etc.)
            # Skip backup and proceed with write
            pass

    target.write_text(json.dumps(values, indent=2) + "\n")


def _int_in_range(values: dict, key: str, low: int, high: int) -> None:
    value = values.get(key)
    # bool is a subclass of int in Python — reject it explicitly so
    # {"profile": true} doesn't sail through as profile 1.
    if not isinstance(value, int) or isinstance(value, bool):
        raise InvalidConfig(f"{key} must be an integer {low}-{high}")
    if not low <= value <= high:
        raise InvalidConfig(f"{key} must be {low}-{high}")


def validate(values: dict) -> dict:
    from . import spectrum

    if not isinstance(values.get("enabled"), bool):
        raise InvalidConfig("enabled must be true or false")
    if not isinstance(values.get("followTheme"), bool):
        raise InvalidConfig("followTheme must be true or false")
    if values.get("mode") not in MODES:
        raise InvalidConfig(f"mode must be one of {', '.join(MODES)}")
    if values.get("effect") not in spectrum.ANIMATED_EFFECTS:
        raise InvalidConfig(
            f"effect must be one of {', '.join(spectrum.ANIMATED_EFFECTS)}"
        )
    _int_in_range(values, "profile", 1, 7)
    # brightness is opt-in: None means "not managed", left untouched on
    # apply — only validate the 0-9 range (and reject the bool-is-an-int
    # trap via _int_in_range) when a level is actually configured.
    if values.get("brightness") is not None:
        _int_in_range(values, "brightness", 0, 9)
    _int_in_range(values, "speed", 0, 4)
    override = values.get("override")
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
