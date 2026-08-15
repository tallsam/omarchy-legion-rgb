import pytest
from lib import theme

SAMPLE = '''mode = "dark"

accent = "#e68e0d"
muted = "#333333"
background = "#121212"
foreground = "#bebebe"
red = "#D35F5F"
'''


def write_theme(root, relative, body=SAMPLE):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)
    return path


def test_prefers_the_v4_state_path(tmp_path):
    write_theme(tmp_path, ".local/state/omarchy/current/theme/colors.toml")
    write_theme(tmp_path, ".config/omarchy/current/theme/colors.toml")
    assert theme.colors_path(home=tmp_path) == tmp_path / theme.V4_PATH


def test_falls_back_to_the_v3_config_path(tmp_path):
    write_theme(tmp_path, ".config/omarchy/current/theme/colors.toml")
    assert theme.colors_path(home=tmp_path) == tmp_path / theme.V3_PATH


def test_raises_when_no_colors_toml_exists(tmp_path):
    # The v3 directory exists with generated files but no colors.toml —
    # exactly the state Omarchy 4 leaves behind.
    stale = tmp_path / ".config/omarchy/current/theme"
    stale.mkdir(parents=True)
    (stale / "colors.fish").write_text("set -U background '#121212'\n")
    with pytest.raises(theme.ThemeNotFound):
        theme.colors_path(home=tmp_path)


def test_load_parses_colour_keys(tmp_path):
    path = write_theme(tmp_path, ".local/state/omarchy/current/theme/colors.toml")
    colors = theme.load(path)
    assert colors["accent"] == "#e68e0d"
    assert colors["mode"] == "dark"


def test_rgb_converts_hex_to_a_tuple():
    assert theme.rgb({"accent": "#e68e0d"}, "accent") == (230, 142, 13)


def test_rgb_uses_the_fallback_for_a_missing_key():
    assert theme.rgb({}, "muted", fallback=(1, 2, 3)) == (1, 2, 3)


def test_rgb_raises_for_a_missing_key_with_no_fallback():
    with pytest.raises(KeyError):
        theme.rgb({}, "accent")


def test_rgb_raises_on_three_digit_hex():
    with pytest.raises(ValueError, match="accent"):
        theme.rgb({"accent": "#fff"}, "accent")


def test_rgb_raises_on_non_hex_string():
    with pytest.raises(ValueError, match="red"):
        theme.rgb({"red": "red"}, "red")
