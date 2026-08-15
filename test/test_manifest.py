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
