import pytest
from lib import config, layout, render, spectrum

COLORS = {"accent": "#e68e0d", "muted": "#333333", "foreground": "#bebebe"}
ACCENT = (0xE6, 0x8E, 0x0D)
MUTED = (0x33, 0x33, 0x33)


def values(**overrides):
    merged = dict(config.DEFAULTS)
    merged.update(overrides)
    return merged


def keycodes_of(effect):
    return spectrum.parse_keycodes(b"\x07\xcb\xc0\x03" + b"\x00\x00\x00" + effect)


def colors_of(effect):
    count = effect[14]
    return [tuple(effect[15 + 3 * i: 18 + 3 * i]) for i in range(count)]


def test_base_color_is_the_theme_accent_by_default():
    assert render.base_color(values(), COLORS) == ACCENT


def test_base_color_prefers_an_explicit_override():
    assert render.base_color(values(override="#ff0000"), COLORS) == (255, 0, 0)


def test_accent_mode_paints_every_led_one_colour():
    effects = render.build(values(mode="accent"), COLORS)
    assert len(effects) == 1
    assert colors_of(effects[0]) == [ACCENT]
    assert keycodes_of(effects[0]) == layout.ALL_KEYS


def test_layered_mode_splits_keyboard_and_strip():
    effects = render.build(values(mode="layered"), COLORS)
    assert len(effects) == 2
    assert colors_of(effects[0]) == [ACCENT]
    assert keycodes_of(effects[0]) == layout.KEYBOARD_KEYS
    assert colors_of(effects[1]) == [MUTED]
    assert keycodes_of(effects[1]) == layout.STRIP_KEYS


def test_layered_mode_falls_back_when_the_theme_lacks_muted():
    effects = render.build(values(mode="layered"), {"accent": "#e68e0d"})
    assert colors_of(effects[1]) == [render.STRIP_FALLBACK]


def test_effect_mode_uses_the_animated_type_and_speed():
    effects = render.build(values(mode="effect", effect="ripple", speed=3), COLORS)
    assert len(effects) == 1
    assert effects[0][3] == spectrum.EFFECTS["ripple"]
    assert effects[0][5] == 3
    assert keycodes_of(effects[0]) == layout.ALL_KEYS


def test_static_modes_use_the_static_effect_type():
    for mode in ("accent", "layered"):
        assert render.build(values(mode=mode), COLORS)[0][3] == spectrum.EFFECTS["static"]


def test_palette_mode_emits_one_effect_per_region_plus_the_strip():
    effects = render.build(values(mode="palette"), COLORS)
    assert len(effects) == len(layout.REGION_ORDER) + 1
    assert keycodes_of(effects[-1]) == layout.STRIP_KEYS


def test_palette_mode_covers_every_keyboard_key():
    effects = render.build(values(mode="palette"), COLORS)
    painted = []
    for effect in effects[:-1]:
        painted.extend(keycodes_of(effect))
    assert sorted(painted) == sorted(layout.KEYBOARD_KEYS)


def test_palette_mode_falls_back_for_theme_colours_it_lacks():
    effects = render.build(values(mode="palette"), {"accent": "#e68e0d"})
    assert len(effects) == len(layout.REGION_ORDER) + 1
    assert colors_of(effects[0]) == [ACCENT]


def test_build_rejects_an_unknown_mode():
    with pytest.raises(ValueError, match="mode"):
        render.build(values(mode="disco"), COLORS)


def test_base_color_rejects_3_digit_hex_override():
    with pytest.raises(ValueError, match="override"):
        render.base_color(values(override="#fff"), COLORS)


def test_base_color_rejects_non_hex_override():
    with pytest.raises(ValueError, match="override"):
        render.base_color(values(override="red"), COLORS)
