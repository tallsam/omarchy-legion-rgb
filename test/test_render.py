import colorsys

import pytest
from lib import config, layout, palette, render, spectrum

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
    # The *selection* is what this test is about; the emitted bytes are that
    # choice after LED gamut mapping.
    assert colors_of(effects[0]) == [render._led_gamut_adjust(ACCENT)]
    assert keycodes_of(effects[0]) == layout.ALL_KEYS


def test_layered_mode_splits_keyboard_and_strip():
    effects = render.build(values(mode="layered"), COLORS)
    assert len(effects) == 2
    assert colors_of(effects[0]) == [render._led_gamut_adjust(ACCENT)]
    assert keycodes_of(effects[0]) == layout.KEYBOARD_KEYS
    assert colors_of(effects[1]) == [render._led_gamut_adjust(MUTED)]
    assert keycodes_of(effects[1]) == layout.STRIP_KEYS


def test_layered_mode_falls_back_when_the_theme_lacks_muted():
    # Previously fell back to a hardcoded #333333 — a colour found nowhere
    # in the theme (the exact "invents a colour the theme never specified"
    # defect fixed everywhere else in this codebase). Blackgold has no
    # `muted`, so this is its actual shape: the strip must now be a
    # same-family relative of the keyboard colour instead of an invented
    # neutral, still visibly distinct (that contrast is the whole point of
    # `layered`), and not read as off.
    effects = render.build(values(mode="layered"), {"accent": "#6E6A58"})
    keyboard_color = colors_of(effects[0])[0]
    strip_color = colors_of(effects[1])[0]

    assert strip_color != (0x33, 0x33, 0x33)  # not the old hardcoded grey
    assert not hasattr(render, "STRIP_FALLBACK")  # the hardcoded constant is gone entirely
    assert palette.distance(keyboard_color, strip_color) >= palette.MIN_DISTANCE
    assert palette._lightness(strip_color) >= palette.MIN_LIGHTNESS  # not near-black / off

    # Same family as the keyboard colour: either genuinely achromatic (no
    # hue to compare) or within a tonal-step hue tolerance of it.
    if palette._saturation(strip_color) >= palette.SATURATION_RAMP_END:
        keyboard_hue = palette._hue_degrees(keyboard_color)
        strip_hue = palette._hue_degrees(strip_color)
        delta = min(abs(keyboard_hue - strip_hue), 360 - abs(keyboard_hue - strip_hue))
        assert delta <= 10, (keyboard_color, strip_color, keyboard_hue, strip_hue)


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
    assert colors_of(effects[0]) == [render._led_gamut_adjust((0x12, 0x34, 0x56))]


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


# -- LED gamut floor: a theme's colours are chosen to read well on a --------
# -- monitor, and washed-out pastels must be lifted before they reach the ---
# -- hardware, regardless of which mode or which anchor produced them ------
#
# On an RGB LED, all three channels are driven hard with nothing around
# them to compare against, so a pale, low-chroma colour — legible as
# "cream" or "gold" on a monitor against a dark UI — reads as washed-out
# pink-white instead. This isn't a synthesis defect: Blackgold's palette is
# arithmetically correct gold, hue and all; it's a display-gamut mismatch,
# fixed once, at the very last step before bytes leave the process. See the
# module comment above `LED_SATURATION_FLOOR` in lib/render.py for the full
# rationale, including why this uses HSV saturation rather than the HLS
# saturation the rest of lib.palette is built on.

BLACKGOLD_SPARSE = {"accent": "#6E6A58", "foreground": "#ebdbb2", "background": "#0D0D0D"}
BLACKGOLD_ACCENT = (0x6E, 0x6A, 0x58)

# The task's own pale/washed entries — Blackgold's palette-mode region
# colours for `function`, `upper`, `lower` (all read as washed pink-white
# verbatim) and `home`, `modifier` (already read as gold verbatim).
BLACKGOLD_PALE = {
    "function": (0xEB, 0xDB, 0xB2),
    "upper": (0xD6, 0xC4, 0x98),
    "lower": (0xC1, 0xAE, 0x7E),
}
BLACKGOLD_ALREADY_GOLD = {
    "home": (0xEA, 0xC7, 0x6D),
    "modifier": (0xD3, 0xB0, 0x56),
}


def test_led_gamut_adjust_lifts_the_pale_blackgold_entries_to_read_as_gold():
    for name, color in BLACKGOLD_PALE.items():
        adjusted = render._led_gamut_adjust(color)
        h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in adjusted))
        # 8-bit rounding means the reconstructed saturation lands a hair
        # under the exact float target — not a design gap, quantisation.
        assert s >= render.LED_SATURATION_FLOOR - 0.005, (name, color, adjusted, s)
        # Hue must not move — it's a saturation lift, not a hue rotation.
        h0, _, _ = colorsys.rgb_to_hsv(*(c / 255 for c in color))
        assert abs(h - h0) * 360 < 1.0, (name, color, adjusted)


def test_led_gamut_adjust_actual_output_for_the_pale_blackgold_entries():
    # Pinned actual output, for visibility — a change here is meaningful and
    # should be looked at, not just re-recorded. These are the three entries
    # the user reported reading as pink; they now map into the vivid band.
    assert render._led_gamut_adjust((0xEB, 0xDB, 0xB2)) == (249, 188, 31)
    assert render._led_gamut_adjust((0xD6, 0xC4, 0x98)) == (249, 186, 31)
    assert render._led_gamut_adjust((0xC1, 0xAE, 0x7E)) == (249, 187, 31)


def test_led_gamut_adjust_preserves_hue_of_already_gold_blackgold_entries():
    # These used to pass through untouched. They no longer do: the hardware
    # calibration added a lightness ceiling, and #eac76d/#d3b056 sit above
    # it. What must survive is the *hue* -- the gamut mapper may move a
    # colour into the readable band but must never change what colour it is.
    for name, color in BLACKGOLD_ALREADY_GOLD.items():
        adjusted = render._led_gamut_adjust(color)
        before = colorsys.rgb_to_hls(*(c / 255 for c in color))[0] * 360
        after = colorsys.rgb_to_hls(*(c / 255 for c in adjusted))[0] * 360
        assert abs(after - before) < 2.0, (name, before, after)
        h, l, sat = colorsys.rgb_to_hls(*(c / 255 for c in adjusted))
        assert render.LED_MIN_LIGHTNESS - 1e-6 <= l <= render.LED_MAX_LIGHTNESS + 1e-6, (name, l)
        # 8-bit quantisation costs a little saturation on the round trip.
        assert sat >= render.LED_SATURATION - 0.01, (name, sat)


def test_led_gamut_adjust_leaves_fully_saturated_colours_alone():
    for hexcode in ("#ff0000", "#00ff00", "#0000ff", "#ff00ff"):
        color = tuple(int(hexcode[i:i + 2], 16) for i in (1, 3, 5))
        assert render._led_gamut_adjust(color) == color, hexcode


def test_led_gamut_adjust_exempts_pure_greyscale():
    # The exemption that matters most: no meaningful hue means nothing to
    # lift. Reuses palette.SATURATION_RAMP_END, this codebase's one
    # achromatic epsilon (see lib/palette.py's module docstring for why a
    # fourth bespoke threshold was deliberately avoided).
    for hexcode in ("#808080", "#404040", "#c0c0c0", "#202020", "#ffffff", "#000000"):
        color = tuple(int(hexcode[i:i + 2], 16) for i in (1, 3, 5))
        adjusted = render._led_gamut_adjust(color)
        assert adjusted == color, hexcode
        assert max(adjusted) - min(adjusted) == 0, hexcode


def test_led_gamut_adjust_never_lowers_lightness_below_the_off_threshold():
    for color in list(BLACKGOLD_PALE.values()) + list(BLACKGOLD_ALREADY_GOLD.values()) + [
        BLACKGOLD_ACCENT, (60, 55, 40), (30, 28, 20),
    ]:
        adjusted = render._led_gamut_adjust(color)
        assert palette._lightness(adjusted) >= palette.MIN_LIGHTNESS, (color, adjusted)


def test_led_gamut_adjust_no_cliff_at_the_ramp_boundary():
    # Sweep HSV saturation through a window straddling
    # palette.SATURATION_RAMP_END (0.10) at a fixed hue/value, and require
    # every per-step redmean distance between consecutive *distinct* inputs
    # to stay small — an imperceptible input change must not flip the
    # output between "left alone" and "snapped to the floor".
    hue = 40 / 360
    previous_color = None
    previous_adjusted = None
    for i in range(50, 200):  # HSV saturation 0.050 .. 0.199
        s = i / 1000
        r, g, b = colorsys.hsv_to_rgb(hue, s, 0.9)
        color = (round(r * 255), round(g * 255), round(b * 255))
        if color == previous_color:
            continue
        adjusted = render._led_gamut_adjust(color)
        if previous_adjusted is not None:
            step = palette.distance(previous_adjusted, adjusted)
            assert step < 40, (i, s, previous_color, color, previous_adjusted, adjusted)
        previous_color, previous_adjusted = color, adjusted


def test_led_gamut_adjust_no_cliff_at_the_floor_value_itself():
    # Same idea, sweeping through LED_SATURATION_FLOOR (0.5) itself, where a
    # colour transitions from "pinned at the floor" to "left alone".
    hue = 40 / 360
    previous_color = None
    previous_adjusted = None
    for i in range(400, 600):  # HSV saturation 0.400 .. 0.599
        s = i / 1000
        r, g, b = colorsys.hsv_to_rgb(hue, s, 0.9)
        color = (round(r * 255), round(g * 255), round(b * 255))
        if color == previous_color:
            continue
        adjusted = render._led_gamut_adjust(color)
        if previous_adjusted is not None:
            step = palette.distance(previous_adjusted, adjusted)
            assert step < 15, (i, s, previous_color, color, previous_adjusted, adjusted)
        previous_color, previous_adjusted = color, adjusted


def test_led_gamut_floor_applies_to_every_mode():
    # accent, layered, palette and effect all route through the same
    # `_led_gamut_adjust` call in `build()` — this pins that none of them
    # skip it, using Blackgold's own washed-out accent (HSV S ~0.20, below
    # the 0.5 floor) as the probe colour.
    raw_accent = BLACKGOLD_ACCENT
    raw_hsv_s = colorsys.rgb_to_hsv(*(c / 255 for c in raw_accent))[1]
    assert raw_hsv_s < render.LED_SATURATION_FLOOR  # sanity: the probe actually needs lifting

    accent_effects = render.build(values(mode="accent"), BLACKGOLD_SPARSE)
    assert colors_of(accent_effects[0])[0] != raw_accent

    layered_effects = render.build(values(mode="layered"), BLACKGOLD_SPARSE)
    assert colors_of(layered_effects[0])[0] != raw_accent

    effect_effects = render.build(values(mode="effect", effect="ripple"), BLACKGOLD_SPARSE)
    assert raw_accent not in colors_of(effect_effects[0])

    palette_effects = render.build(values(mode="palette"), BLACKGOLD_SPARSE)
    strip_color = colors_of(palette_effects[-1])[0]
    assert strip_color != raw_accent


def test_palette_mode_region_colours_stay_distinct_after_the_gamut_floor():
    # The floor is applied per-slot, independently — verify it doesn't
    # accidentally collapse two previously-distinct region colours onto
    # each other for Blackgold's actual shape. This is not hypothetical:
    # before `_adjust_and_respace` existed, flooring every pale region to
    # the same saturation collapsed `function` to within 14 redmean units
    # of the untouched `home` (both same hue family, similar lightness) —
    # nowhere near MIN_DISTANCE (60).
    effects = render.build(values(mode="palette"), BLACKGOLD_SPARSE)
    region_colors = [colors_of(effect)[0] for effect in effects[:-1]]
    assert len(set(region_colors)) == len(region_colors), region_colors
    for i, a in enumerate(region_colors):
        for b in region_colors[i + 1:]:
            assert palette.distance(a, b) >= palette.MIN_DISTANCE, (a, b)


def test_palette_mode_actual_output_for_blackgold():
    # Pinned end-to-end output for Blackgold's real shape, for visibility.
    # Every entry sits in the vivid band the hardware can render: full
    # saturation, mid lightness, hues spread ~16 degrees inside the gold
    # family. Tone variation is gone because this panel cannot express it.
    effects = render.build(values(mode="palette"), BLACKGOLD_SPARSE)
    region_colors = [colors_of(effect)[0] for effect in effects[:-1]]
    assert dict(zip(layout.REGION_ORDER, region_colors)) == {
        "function": (249, 188, 31),
        "number": (193, 159, 5),
        "upper": (232, 167, 6),
        "home": (174, 127, 5),
        "lower": (224, 133, 6),
        "modifier": (248, 213, 7),
    }

FULL_PASTEL_THEME = {
    "accent": "#e68e0d",
    "red": "#f38ba8",
    "yellow": "#f9e2af",
    "green": "#a6e3a1",
    "cyan": "#94e2d5",
    "blue": "#89b4fa",
    "magenta": "#f5c2e7",
}


def test_palette_mode_preserves_hue_of_a_full_named_theme_even_though_bytes_change():
    effects = render.build(values(mode="palette"), FULL_PASTEL_THEME)
    region_colors = [colors_of(effect)[0] for effect in effects[:-1]]
    named_order = ["red", "yellow", "green", "cyan", "blue", "magenta"]

    any_byte_changed = False
    for name, emitted in zip(named_order, region_colors):
        raw = tuple(int(FULL_PASTEL_THEME[name][i:i + 2], 16) for i in (1, 3, 5))
        if emitted != raw:
            any_byte_changed = True
        raw_hue = palette._hue_degrees(raw)
        emitted_hue = palette._hue_degrees(emitted)
        delta = min(abs(raw_hue - emitted_hue), 360 - abs(raw_hue - emitted_hue))
        assert delta < 1.0, (name, raw, emitted, raw_hue, emitted_hue)

    assert any_byte_changed  # the relaxed invariant actually engages for this theme
