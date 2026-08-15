import json
import os
import pytest
from lib import config, spectrum


def test_load_returns_defaults_when_no_file_exists(tmp_path):
    assert config.load(home=tmp_path) == config.DEFAULTS


def test_defaults_target_profile_7_and_follow_the_theme():
    assert config.DEFAULTS["profile"] == 7
    assert config.DEFAULTS["followTheme"] is True
    assert config.DEFAULTS["mode"] == "accent"
    assert config.DEFAULTS["override"] is None


def test_defaults_leave_brightness_unmanaged():
    # None means "leave the hardware's own brightness alone" — every apply
    # used to stomp it to 9 (max); now that's opt-in only.
    assert config.DEFAULTS["brightness"] is None


def test_load_merges_partial_files_over_defaults(tmp_path):
    target = config.path(home=tmp_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"mode": "layered"}))
    loaded = config.load(home=tmp_path)
    assert loaded["mode"] == "layered"
    assert loaded["brightness"] == config.DEFAULTS["brightness"]


def test_update_persists_and_returns_the_merged_config(tmp_path):
    result = config.update(home=tmp_path, mode="effect", brightness=4)
    assert result["mode"] == "effect"
    assert config.load(home=tmp_path)["brightness"] == 4


def test_update_rejects_an_unknown_mode(tmp_path):
    with pytest.raises(config.InvalidConfig, match="mode"):
        config.update(home=tmp_path, mode="disco")


def test_update_rejects_a_profile_outside_1_to_7(tmp_path):
    with pytest.raises(config.InvalidConfig, match="profile"):
        config.update(home=tmp_path, profile=9)


def test_update_rejects_a_malformed_override_colour(tmp_path):
    with pytest.raises(config.InvalidConfig, match="override"):
        config.update(home=tmp_path, override="blue")


def test_update_accepts_a_hex_override_and_clearing_it(tmp_path):
    assert config.update(home=tmp_path, override="#ff0000")["override"] == "#ff0000"
    assert config.update(home=tmp_path, override=None)["override"] is None


def test_load_falls_back_to_defaults_on_corrupt_json(tmp_path):
    target = config.path(home=tmp_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("{not json")
    assert config.load(home=tmp_path) == config.DEFAULTS


def test_load_on_malformed_json_is_side_effect_free(tmp_path, capsys):
    # load() should warn but leave file unchanged, create no backup
    target = config.path(home=tmp_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    bad_content = '{"mode": "effect", this is broken'
    target.write_text(bad_content)

    # Plain load() is read-only
    result = config.load(home=tmp_path)
    assert result == config.DEFAULTS

    # File still exists unchanged
    assert target.exists()
    assert target.read_text() == bad_content

    # No backup created yet
    backup = target.parent / "legion-rgb.json.bak"
    assert not backup.exists()

    # Warning printed to stderr
    captured = capsys.readouterr()
    assert "malformed" in captured.err.lower()


def test_update_backs_up_malformed_and_overwrites(tmp_path, capsys):
    target = config.path(home=tmp_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    bad_content = '{"mode": "effect", this is broken'
    target.write_text(bad_content)

    # Update should succeed despite malformed file — load() returns defaults,
    # validation passes, save() creates backup then writes new config
    config.update(home=tmp_path, brightness=5)

    # Original backed up with intact content
    backup = target.parent / "legion-rgb.json.bak"
    assert backup.exists()
    assert backup.read_text() == bad_content

    # New config written
    loaded = config.load(home=tmp_path)
    assert loaded["brightness"] == 5


def test_update_that_fails_validation_leaves_malformed_file_untouched(tmp_path):
    target = config.path(home=tmp_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    bad_content = '{"mode": "effect", this is broken'
    target.write_text(bad_content)

    # Update fails validation before reaching save()
    with pytest.raises(config.InvalidConfig):
        config.update(home=tmp_path, mode="disco")

    # Original file unchanged, no backup created
    assert target.read_text() == bad_content
    backup = target.parent / "legion-rgb.json.bak"
    assert not backup.exists()


def test_second_corruption_does_not_clobber_first_backup(tmp_path):
    target = config.path(home=tmp_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    first_content = '{"mode": "effect", this is broken'
    target.write_text(first_content)

    # First update creates backup
    config.update(home=tmp_path, brightness=5)
    backup = target.parent / "legion-rgb.json.bak"
    assert backup.read_text() == first_content

    # Corrupt the file again with different content
    second_content = '{"profile": 99, also broken'
    target.write_text(second_content)

    # Second update — backup already exists, so it's not overwritten
    config.update(home=tmp_path, brightness=6)

    # First backup preserved, second corruption lost
    assert backup.read_text() == first_content


def test_update_accepts_every_animated_effect(tmp_path):
    for name in spectrum.ANIMATED_EFFECTS:
        assert config.update(home=tmp_path, effect=name)["effect"] == name


def test_update_accepts_none_brightness(tmp_path):
    assert config.update(home=tmp_path, brightness=None)["brightness"] is None


def test_update_accepts_an_in_range_brightness(tmp_path):
    assert config.update(home=tmp_path, brightness=0)["brightness"] == 0
    assert config.update(home=tmp_path, brightness=9)["brightness"] == 9


def test_update_rejects_a_brightness_outside_0_to_9(tmp_path):
    with pytest.raises(config.InvalidConfig, match="brightness"):
        config.update(home=tmp_path, brightness=10)
    with pytest.raises(config.InvalidConfig, match="brightness"):
        config.update(home=tmp_path, brightness=-1)


def test_update_rejects_a_bool_brightness(tmp_path):
    # bool is a subclass of int in Python — {"brightness": true} must not
    # sail through as brightness 1.
    with pytest.raises(config.InvalidConfig, match="brightness"):
        config.update(home=tmp_path, brightness=True)


def test_update_rejects_a_float_brightness(tmp_path):
    with pytest.raises(config.InvalidConfig, match="brightness"):
        config.update(home=tmp_path, brightness=1.5)


def test_update_rejects_a_string_brightness(tmp_path):
    with pytest.raises(config.InvalidConfig, match="brightness"):
        config.update(home=tmp_path, brightness="4")


def test_validate_rejects_non_bool_enabled(tmp_path):
    with pytest.raises(config.InvalidConfig, match="enabled"):
        config.update(home=tmp_path, enabled="yes")


def test_validate_rejects_non_bool_followTheme(tmp_path):
    with pytest.raises(config.InvalidConfig, match="followTheme"):
        config.update(home=tmp_path, followTheme="on")


def test_save_succeeds_on_write_only_existing_file(tmp_path):
    # Skip if running as root — permission bits are bypassed
    if os.getuid() == 0:
        pytest.skip("test requires non-root user")

    target = config.path(home=tmp_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    # Create file with write-only permissions (not readable)
    target.write_text("old content")
    os.chmod(target, 0o200)

    # save() should complete successfully despite unreadable target
    config.save({"mode": "effect", "brightness": 7}, home=tmp_path)

    # Restore read permissions to verify the new contents landed
    os.chmod(target, 0o644)
    loaded = config.load(home=tmp_path)
    assert loaded["mode"] == "effect"
    assert loaded["brightness"] == 7
