import json
import os
from contextlib import contextmanager

import pytest
from lib import cli, config, layout, spectrum, render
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
    # Brightness is opt-in (see test_apply_leaves_brightness_untouched_by_default
    # below) — configure one explicitly so this test can still exercise the
    # write-ordering invariant.
    config.update(home=home, brightness=4)
    cli.main(["apply"], home=home, device_factory=factory)
    effect_writes = [w for w in io.writes if w[1] == spectrum.OP_EFFECT_CHANGE]
    assert len(effect_writes) == 1
    assert effect_writes[0][4] == 7

    # The brightness write (0xCE) lands wherever the currently-selected slot
    # is, so it must not go out until after we've selected slot 7 (0xC8).
    profile_change_index = next(
        i for i, (_, data) in enumerate(io.events) if data[1] == spectrum.OP_PROFILE_CHANGE
    )
    brightness_index = next(
        i for i, (_, data) in enumerate(io.events) if data[1] == spectrum.OP_BRIGHTNESS
    )
    assert profile_change_index < brightness_index


def test_apply_leaves_brightness_untouched_by_default(home, recorder):
    # DEFAULTS["brightness"] is None ("not managed") — a plain apply must not
    # write the brightness opcode (0xCE) at all, so it never stomps whatever
    # level the user had set on the hardware itself.
    io, factory = recorder
    cli.main(["apply"], home=home, device_factory=factory)
    assert not any(w[1] == spectrum.OP_BRIGHTNESS for w in io.writes)


def test_apply_writes_brightness_when_explicitly_configured(home, recorder):
    io, factory = recorder
    config.update(home=home, brightness=4)
    cli.main(["apply"], home=home, device_factory=factory)
    assert any(w[1] == spectrum.OP_BRIGHTNESS and w[4] == 4 for w in io.writes)


def test_brightness_auto_returns_control_to_the_hardware(home, recorder):
    io, factory = recorder
    cli.main(["brightness", "4"], home=home, device_factory=factory)
    assert config.load(home=home)["brightness"] == 4
    assert any(w[1] == spectrum.OP_BRIGHTNESS for w in io.writes)

    io.writes.clear()
    cli.main(["brightness", "auto"], home=home, device_factory=factory)
    assert config.load(home=home)["brightness"] is None
    assert not any(w[1] == spectrum.OP_BRIGHTNESS for w in io.writes)


def test_brightness_subcommand_rejects_a_non_numeric_non_auto_value(home, recorder, capsys):
    io, factory = recorder
    assert cli.main(["brightness", "bogus"], home=home, device_factory=factory) == 2
    assert "brightness" in capsys.readouterr().err


def test_apply_makes_no_device_writes_when_render_build_fails(home, recorder, monkeypatch):
    io, factory = recorder

    def explode(values, colors, keyboard_color=None):
        raise ValueError("unknown mode 'disco'")

    monkeypatch.setattr(cli.render, "build", explode)
    assert cli.main(["apply"], home=home, device_factory=factory) == 2
    assert io.writes == []


def test_apply_is_a_no_op_when_disabled(home, recorder):
    io, factory = recorder
    config.update(home=home, enabled=False)
    cli.main(["apply"], home=home, device_factory=factory)
    assert io.writes == []


def _first_effect_color(io):
    """Extract the single colour of the first effect from the last write."""
    packet = io.writes[-1]
    # [07 CB C0 03] header + [profile, 01, 01] payload + effect_no + 13-byte
    # header block + 1 colour-count byte, then colours.
    offset = 4 + 3 + 1 + 13 + 1
    return tuple(packet[offset:offset + 3])


def test_apply_prefers_keyboard_rgb_over_the_theme_accent(home, recorder):
    io, factory = recorder
    kb_path = home / ".local/state/omarchy/current/theme/keyboard.rgb"
    kb_path.write_text("#123456\n")
    # Default mode is "accent" — a single static effect painted with
    # base_color, so its one colour directly reflects the precedence.
    cli.main(["apply"], home=home, device_factory=factory)
    assert _first_effect_color(io) == render._led_gamut_adjust((0x12, 0x34, 0x56))


def test_apply_falls_back_to_accent_when_keyboard_rgb_is_absent(home, recorder):
    io, factory = recorder
    cli.main(["apply"], home=home, device_factory=factory)
    assert _first_effect_color(io) == render._led_gamut_adjust((0xE6, 0x8E, 0x0D))


def test_apply_override_still_beats_keyboard_rgb(home, recorder):
    io, factory = recorder
    kb_path = home / ".local/state/omarchy/current/theme/keyboard.rgb"
    kb_path.write_text("#123456\n")
    config.update(home=home, override="#ff0000")
    cli.main(["apply"], home=home, device_factory=factory)
    assert _first_effect_color(io) == (0xFF, 0x00, 0x00)


def test_apply_degrades_gracefully_when_keyboard_rgb_is_malformed(home, recorder):
    io, factory = recorder
    kb_path = home / ".local/state/omarchy/current/theme/keyboard.rgb"
    kb_path.write_text("not-a-colour")
    assert cli.main(["apply"], home=home, device_factory=factory) == 0
    assert _first_effect_color(io) == render._led_gamut_adjust((0xE6, 0x8E, 0x0D))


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


def test_status_includes_the_animated_effect_list(home, recorder, capsys):
    # The QML picker offers one row per animated effect and must learn the
    # set from the plugin rather than keeping its own hardcoded copy that
    # could drift from spectrum.ANIMATED_EFFECTS — status is already fetched
    # on every picker open/reload, so it's the natural place to publish it.
    io, factory = recorder
    assert cli.main(["status"], home=home, device_factory=factory) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["effects"] == list(spectrum.ANIMATED_EFFECTS)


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


def test_apply_with_an_invalid_stored_profile_exits_2_instead_of_raising(home, recorder, capsys):
    io, factory = recorder
    target = config.path(home=home)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({**config.DEFAULTS, "profile": 99}))
    assert cli.main(["apply"], home=home, device_factory=factory) == 2


def test_apply_exits_2_instead_of_raising_when_stored_profile_is_a_string(home, recorder, capsys):
    io, factory = recorder
    target = config.path(home=home)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({**config.DEFAULTS, "profile": "7"}))
    assert cli.main(["apply"], home=home, device_factory=factory) == 2
    assert "profile" in capsys.readouterr().err


def test_apply_exits_2_instead_of_raising_when_stored_brightness_is_a_float(home, recorder, capsys):
    io, factory = recorder
    target = config.path(home=home)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({**config.DEFAULTS, "brightness": 1.5}))
    assert cli.main(["apply"], home=home, device_factory=factory) == 2
    assert "brightness" in capsys.readouterr().err


def test_apply_exits_2_instead_of_raising_when_stored_effect_is_unknown(home, recorder, capsys):
    io, factory = recorder
    target = config.path(home=home)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({**config.DEFAULTS, "mode": "effect", "effect": "nope"}))
    assert cli.main(["apply"], home=home, device_factory=factory) == 2
    assert "effect" in capsys.readouterr().err


def test_apply_does_not_crash_when_the_config_file_is_unreadable(home, recorder):
    if os.getuid() == 0:
        pytest.skip("test requires non-root user")
    io, factory = recorder
    target = config.path(home=home)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({**config.DEFAULTS, "profile": 99}))
    os.chmod(target, 0o000)
    try:
        # Unreadable is treated like a missing file: load() falls back to
        # DEFAULTS rather than raising or letting PermissionError escape.
        assert cli.main(["apply"], home=home, device_factory=factory) == 0
    finally:
        os.chmod(target, 0o644)


def test_apply_works_through_a_context_manager_device_factory(home):
    io = FakeIo()
    device = spectrum.Device(io, sleep=lambda _: None)

    @contextmanager
    def factory():
        yield device

    assert cli.main(["apply"], home=home, device_factory=factory) == 0
    effect_writes = [w for w in io.writes if w[1] == spectrum.OP_EFFECT_CHANGE]
    assert len(effect_writes) == 1
    assert effect_writes[0][4] == 7


def test_effect_subcommand_persists_the_effect_name(home, recorder):
    io, factory = recorder
    assert cli.main(["effect", "ripple"], home=home, device_factory=factory) == 0
    assert config.load(home=home)["effect"] == "ripple"


def test_effect_subcommand_with_speed_persists_both(home, recorder):
    io, factory = recorder
    assert cli.main(["effect", "ripple", "3"], home=home, device_factory=factory) == 0
    loaded = config.load(home=home)
    assert loaded["effect"] == "ripple"
    assert loaded["speed"] == 3


def test_apply_lets_an_unknown_keycode_error_propagate(home, recorder, monkeypatch):
    io, factory = recorder

    def explode(values, colors, keyboard_color=None):
        raise layout.UnknownKeycodeError("refusing to emit unverified keycodes: 0xff")

    monkeypatch.setattr(cli.render, "build", explode)
    with pytest.raises(layout.UnknownKeycodeError):
        cli.main(["apply"], home=home, device_factory=factory)


def test_install_udev_subcommand_defaults_to_sudo(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(cli.udev, "install", lambda **kwargs: calls.append(kwargs) or 0)
    assert cli.main(["install-udev"], home=tmp_path) == 0
    assert calls == [{"elevate": "sudo"}]


def test_install_udev_subcommand_pkexec_flag_selects_pkexec(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(cli.udev, "install", lambda **kwargs: calls.append(kwargs) or 0)
    assert cli.main(["install-udev", "--pkexec"], home=tmp_path) == 0
    assert calls == [{"elevate": "pkexec"}]


def test_install_udev_subcommand_clears_the_stale_notified_marker_on_success(tmp_path, monkeypatch):
    # The notification's click action is exactly `install-udev --pkexec`
    # (lib/notify.py), so a successful run here is the one place that
    # actually resolves the problem the marker exists to avoid re-nagging
    # about — this is where it must be cleared, not only inside setup.run(),
    # since setup only ever auto-runs once and never observes the fix.
    from lib import setup as setup_module

    monkeypatch.setattr(cli.udev, "install", lambda **kwargs: 0)
    marker = setup_module.notified_path(home=tmp_path)
    marker.parent.mkdir(parents=True)
    marker.write_text("1\n")

    assert cli.main(["install-udev"], home=tmp_path) == 0
    assert not marker.exists()


def test_install_udev_subcommand_leaves_the_notified_marker_when_it_fails(tmp_path, monkeypatch):
    from lib import setup as setup_module

    monkeypatch.setattr(cli.udev, "install", lambda **kwargs: 1)
    marker = setup_module.notified_path(home=tmp_path)
    marker.parent.mkdir(parents=True)
    marker.write_text("1\n")

    assert cli.main(["install-udev"], home=tmp_path) == 1
    assert marker.exists()  # still unresolved — don't silently drop the record


def test_notified_marker_round_trip_after_install_udev_fixes_the_device(tmp_path, monkeypatch):
    # The scenario the review flagged: notification sent while unwritable ->
    # install-udev succeeds (the notification's own click action) -> marker
    # cleared -> a later regression notifies again instead of staying silent.
    from lib import setup as setup_module

    class OkRunner:
        def __call__(self, cmd, **kwargs):
            class Result:
                returncode = 0

            return Result()

    runner = OkRunner()
    notify_calls = []

    def fake_notifier(cli_path, runner=None):
        notify_calls.append(cli_path)
        return 0

    setup_module.run(
        runner=runner, home=tmp_path, find_device_path=lambda: "/dev/hidraw3",
        access=lambda path, mode: False, notifier=fake_notifier,
    )
    assert len(notify_calls) == 1
    assert setup_module.notified_path(home=tmp_path).exists()

    monkeypatch.setattr(cli.udev, "install", lambda **kwargs: 0)
    assert cli.main(["install-udev"], home=tmp_path) == 0
    assert not setup_module.notified_path(home=tmp_path).exists()

    setup_module.run(
        runner=runner, home=tmp_path, find_device_path=lambda: "/dev/hidraw3",
        access=lambda path, mode: False, notifier=fake_notifier,
    )
    assert len(notify_calls) == 2


def test_setup_subcommand_prints_the_summary_and_returns_its_exit_code(capsys, monkeypatch):
    monkeypatch.setattr(cli.setup, "run", lambda **kwargs: (0, "hooks: installed"))
    assert cli.main(["setup"]) == 0
    assert "hooks: installed" in capsys.readouterr().out


def test_setup_subcommand_propagates_a_nonzero_exit_code(capsys, monkeypatch):
    monkeypatch.setattr(cli.setup, "run", lambda **kwargs: (1, "hooks: FAILED"))
    assert cli.main(["setup"]) == 1


def test_setup_subcommand_passes_home_through(tmp_path, monkeypatch):
    received = {}

    def fake_run(**kwargs):
        received.update(kwargs)
        return (0, "ok")

    monkeypatch.setattr(cli.setup, "run", fake_run)
    cli.main(["setup"], home=tmp_path)
    assert received["home"] == tmp_path
