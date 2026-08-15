import os

from lib import setup


class FakeRunner:
    """Records invocations; returns a configurable exit code per script basename."""

    def __init__(self, returncodes=None):
        self.calls = []
        self.returncodes = returncodes or {}

    def __call__(self, cmd, **kwargs):
        self.calls.append((cmd, kwargs))

        class Result:
            pass

        script_name = os.path.basename(cmd[0])
        Result.returncode = self.returncodes.get(script_name, 0)
        return Result()


def test_setup_installs_hooks_via_the_existing_installer_script(tmp_path):
    runner = FakeRunner()
    setup.run(runner=runner, home=tmp_path, find_device_path=lambda: None, notifier=lambda *a, **k: 0)
    names = [os.path.basename(cmd[0]) for cmd, _ in runner.calls]
    assert "omarchy-legion-rgb-install-hooks" in names


def test_setup_installs_the_menu_row_via_the_existing_installer_script(tmp_path):
    runner = FakeRunner()
    setup.run(runner=runner, home=tmp_path, find_device_path=lambda: None, notifier=lambda *a, **k: 0)
    names = [os.path.basename(cmd[0]) for cmd, _ in runner.calls]
    assert "omarchy-legion-rgb-menu-install" in names


def test_setup_runs_installers_against_the_given_home(tmp_path):
    runner = FakeRunner()
    setup.run(runner=runner, home=tmp_path, find_device_path=lambda: None, notifier=lambda *a, **k: 0)
    for _, kwargs in runner.calls:
        assert kwargs.get("env", {}).get("HOME") == str(tmp_path)


def test_setup_exits_0_and_writes_the_marker_when_hooks_and_menu_succeed(tmp_path):
    runner = FakeRunner()
    code, _ = setup.run(runner=runner, home=tmp_path, find_device_path=lambda: None, notifier=lambda *a, **k: 0)
    assert code == 0
    assert setup.marker_path(home=tmp_path).exists()


def test_setup_marker_lives_under_state_not_config(tmp_path):
    marker = setup.marker_path(home=tmp_path)
    assert ".local/state/omarchy-legion-rgb" in str(marker)
    assert "setup-v1" == marker.name


def test_setup_exits_nonzero_and_skips_the_marker_when_hooks_install_fails(tmp_path):
    runner = FakeRunner(returncodes={"omarchy-legion-rgb-install-hooks": 1})
    code, summary = setup.run(runner=runner, home=tmp_path, find_device_path=lambda: None, notifier=lambda *a, **k: 0)
    assert code != 0
    assert not setup.marker_path(home=tmp_path).exists()
    assert "hooks" in summary.lower()


def test_setup_exits_nonzero_and_skips_the_marker_when_menu_install_fails(tmp_path):
    runner = FakeRunner(returncodes={"omarchy-legion-rgb-menu-install": 1})
    code, summary = setup.run(runner=runner, home=tmp_path, find_device_path=lambda: None, notifier=lambda *a, **k: 0)
    assert code != 0
    assert not setup.marker_path(home=tmp_path).exists()


def test_setup_reports_device_present_and_writable_without_notifying(tmp_path):
    runner = FakeRunner()
    notify_calls = []
    code, summary = setup.run(
        runner=runner,
        home=tmp_path,
        find_device_path=lambda: "/dev/hidraw3",
        access=lambda path, mode: True,
        notifier=lambda *a, **k: notify_calls.append((a, k)),
    )
    assert code == 0
    assert notify_calls == []
    assert "/dev/hidraw3" in summary
    assert "writable" in summary.lower()


def test_setup_notifies_when_the_device_is_present_but_not_writable(tmp_path):
    runner = FakeRunner()
    notify_calls = []

    def fake_notifier(cli_path, runner=None):
        notify_calls.append((cli_path, runner))
        return 0

    code, summary = setup.run(
        runner=runner,
        home=tmp_path,
        find_device_path=lambda: "/dev/hidraw3",
        access=lambda path, mode: False,
        notifier=fake_notifier,
    )
    # Missing udev access is not setup's own failure to fix — it already
    # did everything it could (hooks + menu row) and reported the rest.
    assert code == 0
    assert len(notify_calls) == 1
    assert "install-udev" in summary


def test_setup_does_not_notify_when_no_matching_device_is_present(tmp_path):
    runner = FakeRunner()
    notify_calls = []
    code, summary = setup.run(
        runner=runner,
        home=tmp_path,
        find_device_path=lambda: None,
        notifier=lambda *a, **k: notify_calls.append((a, k)),
    )
    assert code == 0
    assert notify_calls == []
    assert "no matching controller found" in summary.lower()


def test_setup_is_idempotent_across_repeated_runs(tmp_path):
    runner = FakeRunner()
    first = setup.run(runner=runner, home=tmp_path, find_device_path=lambda: None, notifier=lambda *a, **k: 0)
    second = setup.run(runner=runner, home=tmp_path, find_device_path=lambda: None, notifier=lambda *a, **k: 0)
    assert first[0] == 0
    assert second[0] == 0
    assert setup.marker_path(home=tmp_path).exists()


def test_setup_does_not_renotify_while_the_device_stays_unwritable(tmp_path):
    # Someone troubleshooting by hand runs `setup` repeatedly; a fresh
    # critical toast every time would be unkind, not helpful.
    runner = FakeRunner()
    notify_calls = []

    def fake_notifier(cli_path, runner=None):
        notify_calls.append(cli_path)
        return 0

    kwargs = dict(
        runner=runner,
        home=tmp_path,
        find_device_path=lambda: "/dev/hidraw3",
        access=lambda path, mode: False,
        notifier=fake_notifier,
    )
    setup.run(**kwargs)
    setup.run(**kwargs)
    setup.run(**kwargs)
    assert len(notify_calls) == 1


def test_setup_renotifies_if_the_device_becomes_unwritable_again_later(tmp_path):
    runner = FakeRunner()
    notify_calls = []

    def fake_notifier(cli_path, runner=None):
        notify_calls.append(cli_path)
        return 0

    # Unwritable, then fixed, then broken again — each unwritable spell
    # should get its own notification.
    setup.run(runner=runner, home=tmp_path, find_device_path=lambda: "/dev/hidraw3",
              access=lambda path, mode: False, notifier=fake_notifier)
    setup.run(runner=runner, home=tmp_path, find_device_path=lambda: "/dev/hidraw3",
              access=lambda path, mode: True, notifier=fake_notifier)
    setup.run(runner=runner, home=tmp_path, find_device_path=lambda: "/dev/hidraw3",
              access=lambda path, mode: False, notifier=fake_notifier)
    assert len(notify_calls) == 2


def test_clear_notified_removes_the_marker_file(tmp_path):
    marker = setup.notified_path(home=tmp_path)
    marker.parent.mkdir(parents=True)
    marker.write_text("1\n")
    setup.clear_notified(home=tmp_path)
    assert not marker.exists()


def test_clear_notified_is_a_noop_when_no_marker_exists(tmp_path):
    # Must not raise — the common case (device was already fine, or setup
    # never ran) has no marker to remove.
    setup.clear_notified(home=tmp_path)
    assert not setup.notified_path(home=tmp_path).exists()


def test_device_status_reports_absent_device():
    status = setup.device_status(find_device_path=lambda: None)
    assert status == {"present": False, "writable": False, "path": None}


def test_device_status_reports_present_and_writable():
    status = setup.device_status(find_device_path=lambda: "/dev/hidraw0", access=lambda path, mode: True)
    assert status == {"present": True, "writable": True, "path": "/dev/hidraw0"}
