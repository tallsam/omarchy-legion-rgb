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


def test_base_color_prefers_keyboard_rgb_over_the_theme_accent():
    assert render.base_color(values(), COLORS, keyboard_color=(1, 2, 3)) == (1, 2, 3)


def test_base_color_override_still_beats_keyboard_rgb():
    result = render.base_color(values(override="#ff0000"), COLORS, keyboard_color=(1, 2, 3))
    assert result == (255, 0, 0)


def test_base_color_falls_back_to_accent_when_keyboard_rgb_is_absent():
    assert render.base_color(values(), COLORS, keyboard_color=None) == ACCENT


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


def test_palette_mode_synthesizes_distinct_colours_when_theme_lacks_named_palette():
    # This used to fall back to a flat ACCENT for every region — the exact
    # "boring, one colour" bug this change fixes. A sparse theme (only
    # accent/foreground/background, Blackgold's real shape) must now produce
    # distinct region colours instead of collapsing to one.
    SPARSE = {"accent": "#6E6A58", "foreground": "#ebdbb2", "background": "#0D0D0D"}
    effects = render.build(values(mode="palette"), SPARSE)
    assert len(effects) == len(layout.REGION_ORDER) + 1
    region_colors = [colors_of(effect)[0] for effect in effects[:-1]]
    assert len(set(region_colors)) == len(layout.REGION_ORDER), region_colors


def test_build_rejects_an_unknown_mode():
    with pytest.raises(ValueError, match="mode"):
        render.build(values(mode="disco"), COLORS)


def test_base_color_rejects_3_digit_hex_override():
    with pytest.raises(ValueError, match="override"):
        render.base_color(values(override="#fff"), COLORS)


def test_base_color_rejects_non_hex_override():
    with pytest.raises(ValueError, match="override"):
        render.base_color(values(override="red"), COLORS)


FULL_PALETTE = {
    "accent": "#e68e0d",
    "red": "#ff0000",
    "yellow": "#ffff00",
    "green": "#00ff00",
    "cyan": "#00ffff",
    "blue": "#0000ff",
    "magenta": "#ff00ff",
}


def test_effect_mode_feeds_the_full_named_palette_by_default():
    effects = render.build(values(mode="effect", effect="ripple"), FULL_PALETTE)
    assert colors_of(effects[0]) == [
        (255, 0, 0), (255, 255, 0), (0, 255, 0),
        (0, 255, 255), (0, 0, 255), (255, 0, 255),
    ]


def test_effect_mode_synthesizes_distinct_colours_for_missing_named_colours():
    # Previously fell back to [ACCENT] * 6 — a monochrome "animation". Now
    # the controller gets 6 genuinely distinct colours to cycle through.
    effects = render.build(values(mode="effect", effect="ripple"), COLORS)
    fed_colors = colors_of(effects[0])
    assert len(fed_colors) == 6
    assert len(set(fed_colors)) == 6, fed_colors


def test_effect_mode_with_override_pins_a_single_colour():
    effects = render.build(
        values(mode="effect", effect="ripple", override="#123456"), FULL_PALETTE
    )
    assert colors_of(effects[0]) == [(0x12, 0x34, 0x56)]


def test_effect_mode_supplies_a_valid_direction_for_direction_effects():
    for name in ("color-wave", "rainbow-wave"):
        effects = render.build(values(mode="effect", effect=name), COLORS)
        direction = effects[0][9]
        assert 1 <= direction <= 4


def test_effect_mode_supplies_a_nonzero_clockwise_for_screw_rainbow():
    effects = render.build(values(mode="effect", effect="screw-rainbow"), COLORS)
    assert effects[0][7] != 0


def test_effect_mode_leaves_direction_and_clockwise_zero_when_unused():
    effects = render.build(values(mode="effect", effect="ripple"), COLORS)
    assert effects[0][7] == 0  # clockwise
    assert effects[0][9] == 0  # direction


def test_effect_mode_zeroes_speed_for_audio_effects():
    effects = render.build(values(mode="effect", effect="audio-bounce", speed=3), COLORS)
    assert effects[0][5] == 0


def test_effect_mode_still_fits_a_single_report_at_worst_case():
    effects = render.build(values(mode="effect", effect="ripple", speed=4), FULL_PALETTE)
    packet = spectrum.build_effect_packet(7, effects)
    assert len(packet) == spectrum.REPORT_SIZE


def test_palette_mode_still_fits_a_single_report_at_worst_case():
    # palette mode is the largest producer: one effect per region (6) plus
    # the strip (1) = 7 effects in a single write, versus effect mode's 1.
    # Region-colour synthesis doesn't change the byte count (still one
    # 3-byte colour per effect either way), but this pins the actual worst
    # case rather than assuming it.
    effects = render.build(values(mode="palette"), FULL_PALETTE)
    assert len(effects) == 7
    packet = spectrum.build_effect_packet(7, effects)
    assert len(packet) <= spectrum.REPORT_SIZE
