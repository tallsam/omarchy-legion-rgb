import json
import pytest
from lib import cli, config, spectrum
from conftest import FakeIo

THEME = '''mode = "dark"
accent = "#e68e0d"
muted = "#333333"
'''


@pytest.fixture
def home(tmp_path):
    theme_file = tmp_path / ".local/state/omarchy/current/theme/colors.toml"
    theme_file.parent.mkdir(parents=True)
    theme_file.write_text(THEME)
    return tmp_path


@pytest.fixture
def recorder():
    io = FakeIo()
    return io, lambda: spectrum.Device(io, sleep=lambda _: None)


def test_mode_subcommand_persists_the_choice(home, recorder):
    io, factory = recorder
    assert cli.main(["mode", "layered"], home=home, device_factory=factory) == 0
    assert config.load(home=home)["mode"] == "layered"


def test_mode_subcommand_rejects_an_unknown_mode(home, recorder, capsys):
    io, factory = recorder
    assert cli.main(["mode", "disco"], home=home, device_factory=factory) == 2
    assert "disco" in capsys.readouterr().err


def test_apply_writes_to_the_configured_profile_only(home, recorder):
    io, factory = recorder
    cli.main(["apply"], home=home, device_factory=factory)
    effect_writes = [w for w in io.writes if w[1] == spectrum.OP_EFFECT_CHANGE]
    assert len(effect_writes) == 1
    assert effect_writes[0][4] == 7


def test_apply_is_a_no_op_when_disabled(home, recorder):
    io, factory = recorder
    config.update(home=home, enabled=False)
    cli.main(["apply"], home=home, device_factory=factory)
    assert io.writes == []


def test_color_subcommand_sets_and_clears_the_override(home, recorder):
    io, factory = recorder
    cli.main(["color", "#ff0000"], home=home, device_factory=factory)
    assert config.load(home=home)["override"] == "#ff0000"
    cli.main(["color", "clear"], home=home, device_factory=factory)
    assert config.load(home=home)["override"] is None


def test_brightness_subcommand_applies_immediately(home, recorder):
    io, factory = recorder
    cli.main(["brightness", "4"], home=home, device_factory=factory)
    assert config.load(home=home)["brightness"] == 4
    assert any(w[1] == spectrum.OP_BRIGHTNESS and w[4] == 4 for w in io.writes)


def test_status_prints_json(home, recorder, capsys):
    io, factory = recorder
    assert cli.main(["status"], home=home, device_factory=factory) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["mode"] == "accent"
    assert printed["accent"] == "#e68e0d"


def test_missing_device_exits_3_with_a_helpful_message(home, capsys):
    def explode():
        raise spectrum.DeviceNotFound("no controller found")

    assert cli.main(["apply"], home=home, device_factory=explode) == 3
    assert "install-udev" in capsys.readouterr().err


def test_help_flag_exits_0(capsys):
    assert cli.main(["--help"]) == 0
    capsys.readouterr()


def test_missing_subcommand_exits_2(capsys):
    assert cli.main([]) == 2
    capsys.readouterr()
