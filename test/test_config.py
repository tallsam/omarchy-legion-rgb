import json
import pytest
from lib import config


def test_load_returns_defaults_when_no_file_exists(tmp_path):
    assert config.load(home=tmp_path) == config.DEFAULTS


def test_defaults_target_profile_7_and_follow_the_theme():
    assert config.DEFAULTS["profile"] == 7
    assert config.DEFAULTS["followTheme"] is True
    assert config.DEFAULTS["mode"] == "accent"
    assert config.DEFAULTS["override"] is None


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
