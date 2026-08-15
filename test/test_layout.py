import pytest
from lib import layout


def test_keyboard_has_101_verified_keys():
    assert len(layout.KEYBOARD_KEYS) == 101
    assert layout.KEYBOARD_KEYS[0] == 0x0001
    assert layout.KEYBOARD_KEYS[-1] == 0x00A7
    assert len(set(layout.KEYBOARD_KEYS)) == 101


def test_strip_has_six_verified_leds():
    assert layout.STRIP_KEYS == [0x01F5, 0x01F6, 0x01F7, 0x01F8, 0x01F9, 0x01FA]


def test_all_keys_is_keyboard_plus_strip():
    assert layout.ALL_KEYS == layout.KEYBOARD_KEYS + layout.STRIP_KEYS
    assert len(layout.ALL_KEYS) == 107


def test_validate_accepts_verified_keycodes():
    assert layout.validate([0x0001, 0x01F5]) == [0x0001, 0x01F5]


def test_validate_rejects_the_phantom_logo():
    # 0x05dd is accepted by the controller but dark on the 16IRX8.
    with pytest.raises(layout.UnknownKeycodeError) as exc:
        layout.validate([0x0001, 0x05DD])
    assert "0x5dd" in str(exc.value)


def test_validate_rejects_unverified_keycodes():
    with pytest.raises(layout.UnknownKeycodeError):
        layout.validate([0x03E9])


def test_regions_partition_the_keyboard_exactly_once():
    seen = []
    for name in layout.REGION_ORDER:
        seen.extend(layout.REGIONS[name])
    assert sorted(seen) == sorted(layout.KEYBOARD_KEYS)
    assert len(seen) == len(set(seen))


def test_every_region_is_non_empty_and_verified():
    for name in layout.REGION_ORDER:
        assert layout.REGIONS[name], f"region {name} is empty"
        layout.validate(layout.REGIONS[name])
