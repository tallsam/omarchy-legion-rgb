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
