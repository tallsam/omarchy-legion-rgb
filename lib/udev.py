"""Installs the hidraw access rule.

Defaults to sudo: the terminal-invoked case (a user running `install-udev`
by hand, or the CLI's usage text pointing them at it) has a terminal for
sudo to prompt in. Pass elevate="pkexec" for the GUI-triggered case instead
— e.g. the notification action `setup`/`lib/notify.py` sends when the
device isn't writable, which has no terminal to prompt in and needs
pkexec's own graphical prompt.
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


def install(
    runner=subprocess.run,
    source: Path | None = None,
    target_dir: Path | None = None,
    elevate: str = "sudo",
) -> int:
    src = Path(source) if source else Path(__file__).resolve().parent.parent / "udev" / RULE_NAME
    dest_dir = Path(target_dir) if target_dir else RULES_DIR
    steps = [
        [elevate, "install", "-m644", str(src), str(dest_dir / RULE_NAME)],
        [elevate, "udevadm", "control", "--reload-rules"],
        [elevate, "udevadm", "trigger", "-s", "hidraw"],
    ]
    for step in steps:
        result = runner(step)
        if result.returncode != 0:
            return result.returncode
    return 0
