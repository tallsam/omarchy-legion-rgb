"""Idempotent first-run setup.

Run automatically, once, by LegionRgb.qml on load (guarded there by the state
marker this module writes — see the QML for that gate; this module itself
runs unconditionally every time it's invoked, whether from the QML's
one-shot call or a user running `omarchy-legion-rgb setup` by hand) and also
usable as a manual escape hatch alongside the individual install commands it
wraps.

Installs the theme-set/post-boot hooks and the menu row by shelling out to
the existing installer scripts rather than reimplementing their logic —
they are already idempotent and self-locating (each finds its own source
files relative to its own path), and duplicating that here would just be a
second copy to keep in sync. Checks, but never repairs, whether the hidraw
device is present and writable; repairing that is `install-udev`'s job,
triggered either by hand or by the notification action this module sends
when the check fails.
"""

import os
import subprocess
from pathlib import Path

from . import notify, spectrum

MARKER_REL_PATH = Path(".local/state/omarchy-legion-rgb/setup-v1")

# Set while the device is known to be present-but-unwritable and a
# notification has already been sent for that spell; cleared as soon as the
# device is seen writable again. Keeps repeated `setup` runs (e.g. someone
# troubleshooting by hand) from re-sending the same critical toast, while
# still notifying again if it breaks a second time.
NOTIFIED_REL_PATH = Path(".local/state/omarchy-legion-rgb/notified-not-writable")

_BIN_DIR = Path(__file__).resolve().parent.parent / "bin"
_INSTALL_HOOKS = "omarchy-legion-rgb-install-hooks"
_INSTALL_MENU = "omarchy-legion-rgb-menu-install"
_CLI = "omarchy-legion-rgb"


def marker_path(home: Path | None = None) -> Path:
    return (Path(home) if home else Path.home()) / MARKER_REL_PATH


def notified_path(home: Path | None = None) -> Path:
    return (Path(home) if home else Path.home()) / NOTIFIED_REL_PATH


def clear_notified(home: Path | None = None) -> None:
    """Clear the "already notified" record.

    Called from wherever the not-writable problem actually gets resolved —
    a successful `install-udev` (see lib/cli.py), which is what the
    notification's own click action runs. `setup.run()`'s writable branch
    also calls this, but in the real flow that branch is rarely what
    observes the fix: `setup` only auto-runs once ever (marker-gated), so
    by the time a user has clicked the notification and fixed the rule,
    nothing calls `setup.run()` again to notice. Without this, a later
    regression would find a stale marker and stay silent.
    """
    notified_path(home).unlink(missing_ok=True)


def _run_script(name: str, runner, home: Path | None) -> int:
    script = _BIN_DIR / name
    kwargs = {}
    if home is not None:
        kwargs["env"] = {**os.environ, "HOME": str(home)}
    result = runner([str(script)], **kwargs)
    return result.returncode


def device_status(find_device_path=spectrum.find_device_path, access=os.access) -> dict:
    """Report presence/writability without ever opening the device."""
    path = find_device_path()
    if path is None:
        return {"present": False, "writable": False, "path": None}
    return {"present": True, "writable": bool(access(path, os.W_OK)), "path": path}


def run(
    runner=subprocess.run,
    home: Path | None = None,
    find_device_path=spectrum.find_device_path,
    access=os.access,
    notifier=notify.notify_device_not_writable,
    cli_path: Path | None = None,
) -> tuple[int, str]:
    """Install hooks and the menu row, report device status. Returns (exit_code, summary).

    Exit 0 whenever hooks and the menu row installed successfully — that is
    everything this command can do. A missing or unwritable device is
    reported, and (when a device is present) a fix is offered via
    notification, but it is not this command's failure: `install-udev`
    (possibly requiring a password prompt this headless call can't satisfy)
    owns fixing it.
    """
    hooks_rc = _run_script(_INSTALL_HOOKS, runner, home)
    menu_rc = _run_script(_INSTALL_MENU, runner, home)

    lines = [
        "hooks: installed" if hooks_rc == 0 else f"hooks: FAILED (exit {hooks_rc})",
        "menu row: installed" if menu_rc == 0 else f"menu row: FAILED (exit {menu_rc})",
    ]

    notified = notified_path(home)
    device = device_status(find_device_path, access)
    if device["present"] and device["writable"]:
        lines.append(f"device: {device['path']} present and writable")
        clear_notified(home)  # a future regression should notify again
    elif device["present"]:
        already_notified = notified.exists()
        lines.append(
            f"device: {device['path']} present but not writable — "
            + (
                "run 'omarchy-legion-rgb install-udev', or grant it from the notification already sent"
                if already_notified
                else "run 'omarchy-legion-rgb install-udev', or grant it from the notification just sent"
            )
        )
        if not already_notified:
            notifier(cli_path or (_BIN_DIR / _CLI), runner=runner)
            notified.parent.mkdir(parents=True, exist_ok=True)
            notified.write_text("1\n")
    else:
        lines.append("device: no matching controller found (wrong machine, or not bound yet)")

    ok = hooks_rc == 0 and menu_rc == 0
    if ok:
        target = marker_path(home)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("1\n")

    return (0 if ok else 1), "\n".join(lines)
