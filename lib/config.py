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
    except FileNotFoundError:
        return values
    except json.JSONDecodeError:
        # Warn but do not modify the file — backup happens in save() if needed
        print(f"Warning: malformed JSON in {target}", file=sys.stderr)
        return values
    if isinstance(stored, dict):
        values.update({k: v for k, v in stored.items() if k in DEFAULTS})
    return values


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


def validate(values: dict) -> dict:
    from . import spectrum

    if not isinstance(values["enabled"], bool):
        raise InvalidConfig("enabled must be true or false")
    if not isinstance(values["followTheme"], bool):
        raise InvalidConfig("followTheme must be true or false")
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
