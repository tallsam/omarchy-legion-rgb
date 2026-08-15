"""Installs the hidraw access rule.

Defaults to sudo: the terminal-invoked case (a user running `install-udev`
by hand, or the CLI's usage text pointing them at it) has a terminal for
sudo to prompt in. Pass elevate="pkexec" for the GUI-triggered case instead
— e.g. the notification action `setup`/`lib/notify.py` sends when the
device isn't writable, which has no terminal to prompt in and needs
pkexec's own graphical prompt.

All three steps (copy the rule, reload udev, trigger it) run inside one
`sh -c` script under a single elevate invocation, so `install-udev` (or its
`--pkexec` notification action) prompts for a password/graphical auth
exactly once instead of once per step.
"""

import shlex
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
    dest = dest_dir / RULE_NAME
    # `&&`-chained so a failing step (e.g. `install` if the source is
    # missing) stops the rest of the sequence, the same guarantee the old
    # three-separate-calls version had — just inside one privileged shell
    # instead of three separate privileged invocations.
    script = " && ".join([
        f"install -m644 {shlex.quote(str(src))} {shlex.quote(str(dest))}",
        "udevadm control --reload-rules",
        "udevadm trigger -s hidraw",
    ])
    try:
        result = runner([elevate, "sh", "-c", script])
    except FileNotFoundError:
        # Runs unattended and detached (a hook, or the notification's click
        # action) — nobody is watching for a traceback here. 127 matches the
        # shell's own "command not found" convention rather than crashing
        # the caller.
        return 127
    return result.returncode
