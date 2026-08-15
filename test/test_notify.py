from pathlib import Path

from lib import notify


class FakeRunner:
    def __init__(self, returncode=0):
        self.calls = []
        self.returncode = returncode

    def __call__(self, cmd, **kwargs):
        self.calls.append((cmd, kwargs))

        class Result:
            returncode = self.returncode

        return Result()


def test_udev_action_command_reruns_install_udev_with_pkexec():
    # No leading `pkexec` here: lib/udev.py's own elevate="pkexec" path runs
    # each privileged step through pkexec itself, so wrapping the whole CLI
    # invocation in another pkexec would double-prompt.
    command = notify.udev_action_command(Path("/opt/legion-rgb/bin/omarchy-legion-rgb"))
    assert command == "/opt/legion-rgb/bin/omarchy-legion-rgb install-udev --pkexec"


def test_udev_action_command_quotes_a_path_containing_a_space():
    # The platform runs this string via `bash -lc`, and it's the only
    # command-building site in the codebase that didn't already quote its
    # path (compare LegionRgb.qml's tool() and Util.shellQuote()). An
    # unquoted space here silently splits the argv wrong — and since the
    # sender (setup) has already exited by the time this is clicked, there
    # is nowhere for that failure to surface.
    command = notify.udev_action_command(Path("/home/sam/My Plugins/omarchy-legion-rgb/bin/omarchy-legion-rgb"))
    assert command == "'/home/sam/My Plugins/omarchy-legion-rgb/bin/omarchy-legion-rgb' install-udev --pkexec"


def test_notify_device_not_writable_sends_a_critical_notification_with_an_exec_action():
    runner = FakeRunner()
    notify.notify_device_not_writable(Path("/opt/legion-rgb/bin/omarchy-legion-rgb"), runner=runner)

    assert len(runner.calls) == 1
    cmd, kwargs = runner.calls[0]
    assert cmd[0] == "omarchy-notification-send"
    assert "-u" in cmd and cmd[cmd.index("-u") + 1] == "critical"
    assert "--exec" in cmd
    exec_command = cmd[cmd.index("--exec") + 1]
    assert exec_command == "/opt/legion-rgb/bin/omarchy-legion-rgb install-udev --pkexec"
    # Headline names the plugin so the toast is identifiable among others.
    assert "Legion RGB" in cmd


def test_notify_device_not_writable_returns_the_runner_exit_code():
    runner = FakeRunner(returncode=1)
    result = notify.notify_device_not_writable(Path("/x/omarchy-legion-rgb"), runner=runner)
    assert result == 1
