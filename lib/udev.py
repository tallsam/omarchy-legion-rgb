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
