import json
from pathlib import Path


def manifest():
    return json.loads(Path("manifest.json").read_text())


def test_declares_both_entry_points():
    data = manifest()
    assert data["id"] == "sam.legion-rgb"
    assert set(data["kinds"]) == {"overlay", "bar-widget"}
    assert data["entryPoints"]["overlay"] == "LegionRgb.qml"
    assert data["entryPoints"]["barWidget"] == "LegionRgbWidget.qml"


def test_entry_point_files_exist():
    for name in manifest()["entryPoints"].values():
        assert Path(name).is_file(), f"{name} is missing"


def test_bar_widget_schema_covers_the_configurable_settings():
    keys = {field["key"] for field in manifest()["barWidget"]["schema"]}
    assert {"mode", "brightness", "effect", "speed", "followTheme"} <= keys


def test_bar_widget_defaults_match_the_config_defaults():
    from lib import config

    defaults = manifest()["barWidget"]["defaults"]
    for key, value in defaults.items():
        assert config.DEFAULTS[key] == value
