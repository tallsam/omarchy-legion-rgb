from pathlib import Path
from lib import udev


class FakeRunner:
    def __init__(self):
        self.calls = []

    def __call__(self, cmd, **kwargs):
        self.calls.append(cmd)

        class Result:
            returncode = 0

        return Result()


def test_rule_matches_the_target_device():
    text = udev.rule_text()
    assert 'ATTRS{idVendor}=="048d"' in text
    assert 'ATTRS{idProduct}=="c988"' in text
    assert 'TAG+="uaccess"' in text
    assert 'GROUP="input"' in text


def test_shipped_rule_file_matches_generated_text():
    shipped = Path("udev") / udev.RULE_NAME
    assert shipped.read_text().strip().endswith(udev.rule_text().strip())


def test_install_copies_the_rule_and_reloads_udev(tmp_path):
    runner = FakeRunner()
    source = tmp_path / "src.rules"
    source.write_text(udev.rule_text())
    assert udev.install(runner=runner, source=source, target_dir=tmp_path / "rules.d") == 0
    commands = [" ".join(c) for c in runner.calls]
    assert any("install" in c for c in commands)
    assert any("udevadm control --reload-rules" in c for c in commands)
    assert any("udevadm trigger" in c for c in commands)


def test_install_runs_a_single_privileged_invocation(tmp_path):
    # A user running `install-udev --pkexec` should see one password prompt,
    # not one per step — so all three steps must go through a single
    # runner() call.
    runner = FakeRunner()
    source = tmp_path / "src.rules"
    source.write_text(udev.rule_text())
    udev.install(runner=runner, source=source, target_dir=tmp_path / "rules.d")
    assert len(runner.calls) == 1


def test_install_chains_steps_so_a_failing_step_stops_the_rest(tmp_path):
    # The three steps live inside one shell script joined with `&&`, so a
    # failing `install` never lets `udevadm` run, even though from Python's
    # side it's a single subprocess call.
    runner = FakeRunner()
    source = tmp_path / "src.rules"
    source.write_text(udev.rule_text())
    udev.install(runner=runner, source=source, target_dir=tmp_path / "rules.d")
    script = runner.calls[0][-1]
    assert script.count("&&") == 2
    assert script.index("install") < script.index("--reload-rules") < script.index("trigger")


def test_install_stops_and_returns_the_code_when_a_step_fails(tmp_path):
    calls = []

    def failing_runner(cmd, **kwargs):
        calls.append(cmd)

        class Result:
            returncode = 1

        return Result()

    source = tmp_path / "src.rules"
    source.write_text(udev.rule_text())
    result = udev.install(runner=failing_runner, source=source, target_dir=tmp_path / "rules.d")
    assert result == 1
    assert len(calls) == 1


def test_install_defaults_to_sudo(tmp_path):
    runner = FakeRunner()
    source = tmp_path / "src.rules"
    source.write_text(udev.rule_text())
    udev.install(runner=runner, source=source, target_dir=tmp_path / "rules.d")
    assert all(cmd[0] == "sudo" for cmd in runner.calls)


def test_install_returns_a_distinct_code_instead_of_raising_when_elevate_is_missing(tmp_path):
    # This runs unattended and detached (the notification's click action, or
    # a hook) — nobody is watching a traceback. A clean non-zero return lets
    # the caller distinguish "not installed" from "the script itself failed"
    # instead of crashing the process.
    def missing_binary_runner(cmd, **kwargs):
        raise FileNotFoundError(f"[Errno 2] No such file or directory: '{cmd[0]}'")

    source = tmp_path / "src.rules"
    source.write_text(udev.rule_text())
    result = udev.install(runner=missing_binary_runner, source=source, target_dir=tmp_path / "rules.d", elevate="pkexec")
    assert result != 0
    assert result != -1


def test_install_uses_pkexec_when_selected():
    # GUI-triggered path (from a notification action): no terminal for sudo
    # to prompt in, so pkexec's own graphical prompt is used instead. Still
    # exactly one privileged invocation, so exactly one graphical prompt.
    runner = FakeRunner()
    source_dir = Path("udev")
    udev.install(runner=runner, source=source_dir / udev.RULE_NAME, target_dir=Path("/tmp/unused"), elevate="pkexec")
    assert len(runner.calls) == 1
    assert runner.calls[0][0] == "pkexec"
    commands = [" ".join(c) for c in runner.calls]
    assert any("install" in c for c in commands)
    assert any("udevadm control --reload-rules" in c for c in commands)
    assert any("udevadm trigger" in c for c in commands)
