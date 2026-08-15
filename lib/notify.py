"""Desktop notification for the not-writable-device case, with a one-click fix.

Uses Omarchy's `--exec` convention (see `omarchy-notification-send` and
`execFromHints` in `/usr/share/omarchy/shell/plugins/notifications/
NotificationLogic.js`) rather than freedesktop libnotify actions: the shell's
own notification daemon runs the whole toast's `--exec` command, detached,
when the card is clicked — and that command outlives the sender, which
matters here because `setup` (the process that sends this notification) has
already exited by the time a user gets around to clicking it. A registered
libnotify action would instead die unanswered as soon as the sender process
that owns it exits.

Modeled directly on the existing first-run-invite pattern for this mechanism,
`/usr/share/omarchy/install/user/first-run/setup-fingerprint.hook`.
"""

import shlex
import subprocess
from pathlib import Path

NOTIFY_BIN = "omarchy-notification-send"


def udev_action_command(cli_path: Path) -> str:
    """The command the notification's click action runs.

    No leading `pkexec` here — `install-udev --pkexec` tells lib/udev.py to
    run each of its own privileged steps through pkexec itself. Wrapping the
    whole CLI invocation in another pkexec would prompt twice.

    cli_path is quoted (shlex.quote, matching every other command-building
    site in this codebase — LegionRgb.qml's tool(), Util.shellQuote())
    because this string is later run via `bash -lc` by the notification
    daemon, long after the process that built it has exited: an unquoted
    space in the path would silently misparse with nowhere left to report
    the failure.
    """
    return f"{shlex.quote(str(cli_path))} install-udev --pkexec"


def notify_device_not_writable(cli_path: Path, runner=subprocess.run) -> int:
    """Send the "grant permission" toast. Returns the notifier's exit code."""
    command = udev_action_command(cli_path)
    result = runner([
        NOTIFY_BIN,
        "-u", "critical",
        "-g", "\U000f030c",  # same glyph as the plugin's menu row (bin/omarchy-legion-rgb-menu-install)
        "Legion RGB",
        "The keyboard controller needs one-time permission to be written to. "
        "Click to grant it.",
        "--exec", command,
    ])
    return result.returncode
