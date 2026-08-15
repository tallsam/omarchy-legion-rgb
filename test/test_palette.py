import colorsys

from lib import palette

BLACKGOLD_ACCENT = (0x6E, 0x6A, 0x58)
BLACKGOLD_FOREGROUND = (0xEB, 0xDB, 0xB2)

# A theme's shape when it only defines the bare Omarchy 4 minimum — this is
# Blackgold's actual shape on this machine: accent, foreground, background,
# nothing else.
SPARSE_COLORS = {
    "accent": "#6E6A58",
    "foreground": "#ebdbb2",
    "background": "#0D0D0D",
}

FULL_COLORS = {
    "accent": "#e68e0d",
    "muted": "#333333",
    "background": "#1e1e2e",
    "foreground": "#cdd6f4",
    "red": "#f38ba8",
    "yellow": "#f9e2af",
    "green": "#a6e3a1",
    "cyan": "#94e2d5",
    "blue": "#89b4fa",
    "magenta": "#f5c2e7",
}


def test_full_palette_theme_is_returned_unchanged():
    # The no-regression case: a theme defining all six named colours must
    # produce exactly those, in PALETTE_NAMES order, untouched by synthesis.
    result = palette.synthesize(FULL_COLORS, 6, base=(0xE6, 0x8E, 0x0D))
    assert result == [
        (0xF3, 0x8B, 0xA8), (0xF9, 0xE2, 0xAF), (0xA6, 0xE3, 0xA1),
        (0x94, 0xE2, 0xD5), (0x89, 0xB4, 0xFA), (0xF5, 0xC2, 0xE7),
    ]


def test_sparse_theme_produces_distinct_colours_not_copies_of_one():
    result = palette.synthesize(SPARSE_COLORS, 6, base=BLACKGOLD_ACCENT)
    assert len(result) == 6
    assert len(set(result)) == 6, f"expected 6 distinct colours, got {result}"


def test_sparse_theme_every_pair_meets_the_minimum_distance():
    result = palette.synthesize(SPARSE_COLORS, 6, base=BLACKGOLD_ACCENT)
    for i, a in enumerate(result):
        for b in result[i + 1:]:
            assert palette.distance(a, b) >= palette.MIN_DISTANCE, (a, b)


def test_no_synthesised_colour_is_effectively_black():
    result = palette.synthesize(SPARSE_COLORS, 6, base=BLACKGOLD_ACCENT)
    for color in result:
        assert palette._lightness(color) >= palette.MIN_LIGHTNESS, color


def test_synthesis_prefers_the_themes_own_anchors_first():
    # Blackgold's accent and foreground are both distinct and lit, so they
    # should appear verbatim in the result rather than being replaced by
    # synthesised variants.
    result = palette.synthesize(SPARSE_COLORS, 6, base=BLACKGOLD_ACCENT)
    assert BLACKGOLD_ACCENT in result
    assert BLACKGOLD_FOREGROUND in result


def test_synthesis_skips_background_as_a_source():
    # background is near-black (#0D0D0D) — including it would put an
    # effectively-off LED in the result.
    near_black = (0x0D, 0x0D, 0x0D)
    result = palette.synthesize(SPARSE_COLORS, 6, base=BLACKGOLD_ACCENT)
    assert near_black not in result


def test_synthesis_uses_partial_named_colours_plus_anchors():
    partial = {**SPARSE_COLORS, "red": "#D35F5F"}
    result = palette.synthesize(partial, 6, base=BLACKGOLD_ACCENT)
    assert (0xD3, 0x5F, 0x5F) == result[0]
    assert len(result) == 6
    assert len(set(result)) == 6


def test_distance_of_identical_colours_is_zero():
    assert palette.distance((10, 20, 30), (10, 20, 30)) == 0


def test_distance_is_symmetric():
    a, b = (255, 0, 0), (0, 255, 0)
    assert palette.distance(a, b) == palette.distance(b, a)


def test_synthesize_is_deterministic():
    a = palette.synthesize(SPARSE_COLORS, 6, base=BLACKGOLD_ACCENT)
    b = palette.synthesize(SPARSE_COLORS, 6, base=BLACKGOLD_ACCENT)
    assert a == b


# A pale pastel seed with no theme colours at all: preserving the seed's own
# (high) lightness/saturation when synthesising variants compresses every
# hue-rotated variant toward white, where redmean distance collapses well
# under MIN_DISTANCE — an actual bug caught by fuzzing during development,
# not a hypothetical.
PASTEL_SEEDS = [
    (191, 224, 231),
    (153, 234, 161),
    (219, 244, 196),
    (160, 188, 153),
    (245, 235, 220),
]


def test_synthesis_still_finds_six_distinct_colours_for_a_pastel_seed_and_no_theme_colours():
    for seed in PASTEL_SEEDS:
        result = palette.synthesize({}, 6, base=seed)
        assert len(result) == 6, (seed, result)
        assert len(set(result)) == 6, (seed, result)
        for i, a in enumerate(result):
            for b in result[i + 1:]:
                assert palette.distance(a, b) >= palette.MIN_DISTANCE, (seed, a, b)


# -- tonal-first synthesis: lightness/saturation as the primary axis -----
#
# The approved spec for this feature is a concrete preview the user chose
# Blackgold's synthesised palette on: every one of the six colours sits in
# the gold/khaki family (hue 43-50 degrees), a *tonal* spread, not a hue
# spread. Hue rotation is a last resort, small nudges only, never enough to
# land on a colour a person would call an unrelated hue (e.g. "purple").


def test_min_distance_accepts_the_approved_preview_spacing():
    # This exact six-colour set is what the user was shown and approved for
    # Blackgold. MIN_DISTANCE must not reject spacing like this — if it
    # does, it's calibrated for the old hue-spread approach, not this one.
    preview = [
        (0x6E, 0x6A, 0x58), (0x8A, 0x85, 0x70), (0xA9, 0xA4, 0x8C),
        (0xEB, 0xDB, 0xB2), (0xC9, 0xB9, 0x8F), (0x4E, 0x4A, 0x3E),
    ]
    for i, a in enumerate(preview):
        for b in preview[i + 1:]:
            assert palette.distance(a, b) >= palette.MIN_DISTANCE, (a, b)


def test_blackgold_synthesis_stays_within_the_gold_family():
    # accent (hue ~49) and foreground (hue ~43) are already only ~6 degrees
    # apart, so a tonal synthesis (hue essentially fixed) should keep the
    # whole six-colour result inside a tight band — nowhere near a hue a
    # person would call purple, green, blue, or red.
    result = palette.synthesize(SPARSE_COLORS, 6, base=BLACKGOLD_ACCENT)
    hues = [palette._hue_degrees(c) for c in result]
    assert max(hues) - min(hues) <= 20, (hues, result)


def test_blackgold_synthesis_contains_no_off_family_hue():
    # Concretely: nothing in the result should be closer to a hue like
    # purple (~280), green (~130), or blue (~210) than it is to gold/khaki
    # (~46, the midpoint of accent's and foreground's own hues).
    result = palette.synthesize(SPARSE_COLORS, 6, base=BLACKGOLD_ACCENT)
    for c in result:
        hue = palette._hue_degrees(c)
        # Shortest angular distance from gold (46 degrees).
        delta = min(abs(hue - 46), 360 - abs(hue - 46))
        assert delta <= 25, (c, hue)


def test_vivid_accent_synthesis_stays_in_the_blue_family():
    # A second sparse shape: one strongly-saturated accent (vivid blue) and
    # a near-white foreground. The near-white foreground is kept verbatim
    # (it's the theme's own colour, low-chroma so hue is close to
    # meaningless), but every colour with real chroma must read as blue —
    # the synthesis must not drift into another hue family.
    colors = {"accent": "#3298fa", "foreground": "#f5f5f0"}
    accent_color = (0x32, 0x98, 0xFA)
    result = palette.synthesize(colors, 6, base=accent_color)
    accent_hue = palette._hue_degrees(accent_color)
    for c in result:
        if palette._saturation(c) < palette.MIN_SATURATION:
            # Below the floor every synthesised colour is guaranteed to
            # clear — this can only be a verbatim low-chroma anchor (the
            # near-white foreground), where hue is noise, not signal.
            continue
        hue = palette._hue_degrees(c)
        delta = min(abs(hue - accent_hue), 360 - abs(hue - accent_hue))
        assert delta <= 25, (c, hue, accent_hue)


# -- achromatic seeds: hue is undefined at zero saturation, not "red" ----
#
# colorsys.rgb_to_hls returns hue 0.0 for any colour at s=0 — that's an
# implementation artefact of hue being mathematically undefined at zero
# saturation, not a claim that the colour is red. Treating it as a real hue
# and then applying a flat MIN_SATURATION manufactures an actual red from a
# grey theme — the same class of bug the tonal-first rewrite exists to
# prevent, in a corner neither approved scenario (Blackgold, vivid blue)
# touches.

ACHROMATIC_GREY = (0x80, 0x80, 0x80)  # #808080 — S == 0.0 exactly


def test_achromatic_anchor_synthesises_greys_not_a_hue():
    result = palette.synthesize({"accent": "#808080"}, 6, base=ACHROMATIC_GREY)
    assert len(result) == 6
    assert len(set(result)) == 6, result
    for c in result:
        # A genuine hue (e.g. the #9A4A4A red this bug used to produce) has
        # R meaningfully higher than G/B; a grey has all three channels
        # within a rounding hair of each other.
        assert max(c) - min(c) <= 2, c


def test_near_achromatic_anchor_stays_grey_rather_than_snapping_to_a_hue():
    # S ~= 0.0157 — small, but nonzero enough to take the ordinary
    # (non-zero-saturation) code path. Its variants should still read as
    # essentially grey: the continuous ramp keeps their saturation low
    # because the seed's own saturation is low, not because of a threshold.
    near_grey = (0x82, 0x80, 0x7E)
    result = palette.synthesize({}, 6, base=near_grey)
    assert len(result) == 6
    for c in result:
        assert max(c) - min(c) <= 20, c


def test_blackgold_output_is_unchanged_by_the_achromatic_fix():
    # Byte-for-byte pin: the achromatic-seed fix (and the later continuous-
    # ramp fix for the boundary cliff) must not perturb either approved
    # scenario. Blackgold's accent saturation (~0.111) sits above
    # palette.SATURATION_RAMP_END (0.10) by design, so the ramp reduces to
    # exactly the old flat MIN_SATURATION floor here.
    result = palette.synthesize(SPARSE_COLORS, 6, base=BLACKGOLD_ACCENT)
    assert result == [
        (110, 106, 88), (235, 219, 178), (154, 140, 74),
        (186, 172, 111), (62, 56, 30), (208, 199, 157),
    ]


def test_vivid_blue_output_is_unchanged_by_the_achromatic_fix():
    colors = {"accent": "#3298fa", "foreground": "#f5f5f0"}
    accent_color = (0x32, 0x98, 0xFA)
    result = palette.synthesize(colors, 6, base=accent_color)
    assert result == [
        (50, 152, 250), (245, 245, 240), (119, 184, 246),
        (0, 117, 228), (186, 217, 247), (0, 82, 160),
    ]


# -- the saturation floor must be continuous, not a cliff -----------------
#
# A *flat* MIN_SATURATION floor made a seed's own saturation irrelevant
# below it: (118,118,130) S=0.0484 and (118,118,131) S=0.0522 — real 8-bit
# colours one RGB unit apart, straddling the old hard achromatic/chromatic
# threshold (0.05) — synthesised a pure grey ladder and a fully-saturated
# blue ladder respectively. `_saturation_floor` must vary smoothly with the
# seed's own saturation instead, so a one-unit RGB change near any
# saturation produces a barely-perceptible change in output, not a jump
# between "grey" and "vivid". These assert the *property* (bounded
# step-to-step change), not hardcoded output values, so they keep working
# if the ramp itself is retuned.


def test_reviewers_boundary_seeds_no_longer_produce_a_saturation_cliff():
    # The exact pair independent review demonstrated the cliff with.
    low, high = (118, 118, 130), (118, 118, 131)
    assert palette._saturation(low) < 0.05 <= palette._saturation(high)
    result_low = palette.synthesize({}, 6, base=low)
    result_high = palette.synthesize({}, 6, base=high)
    mean_low = sum(palette._saturation(c) for c in result_low) / 6
    mean_high = sum(palette._saturation(c) for c in result_high) / 6
    # Before the fix: mean_low ~= 0 (pure grey), mean_high ~= 1.0 (fully
    # saturated) — a jump of about 1.0. A one-RGB-unit input change must
    # not move mean output saturation by more than a small fraction of that.
    assert abs(mean_high - mean_low) < 0.05, (mean_low, mean_high)


def test_saturation_floor_is_continuous_across_a_fine_sweep():
    # Walk a seed's saturation in small steps across the old 0.05 cliff
    # (and beyond, into SATURATION_RAMP_END) and require every consecutive
    # step's mean output saturation to move only a small amount — no single
    # step change anywhere close to the old cliff's ~1.0 jump.
    hue, lightness = 0.66667, 0.485
    previous_mean = None
    for i in range(0, 121):  # saturation 0.000 .. 0.120 in steps of 0.001
        s = i * 0.001
        r, g, b = colorsys.hls_to_rgb(hue, lightness, s)
        seed = (round(r * 255), round(g * 255), round(b * 255))
        result = palette.synthesize({}, 6, base=seed)
        assert len(result) == 6 and len(set(result)) == 6, seed
        mean_s = sum(palette._saturation(c) for c in result) / len(result)
        if previous_mean is not None:
            assert abs(mean_s - previous_mean) < 0.05, (i, seed, previous_mean, mean_s)
        previous_mean = mean_s


def test_saturation_floor_ramps_from_zero_to_min_saturation():
    # The ramp's own defining property: floor(0) == 0 (a grey seed's
    # variants stay grey), floor(>=SATURATION_RAMP_END) == MIN_SATURATION
    # exactly (required so Blackgold/vivid-blue reproduce their pinned,
    # pre-ramp output), and it's monotonic non-decreasing in between.
    assert palette._saturation_floor(0.0) == 0.0
    assert palette._saturation_floor(palette.SATURATION_RAMP_END) == palette.MIN_SATURATION
    assert palette._saturation_floor(1.0) == palette.MIN_SATURATION
    floors = [palette._saturation_floor(i / 1000) for i in range(0, 1001)]
    assert floors == sorted(floors)


# -- `seeds` must be a snapshot of the anchors, not an alias of `result` --
#
# `seeds = result if result else [base]` (before the fix) returns the same
# list object as `result` whenever `result` is non-empty — not a copy. As
# pass 1 appends synthesised variants to `result`, that mutation was
# silently visible through `seeds` too (same underlying list), so pass 2
# ended up iterating over pass 1's own synthesised output as additional
# "seeds", each independently clearing SATURATION_RAMP_END and getting the
# full flat MIN_SATURATION floor — reintroducing a smaller-scale version of
# the saturation cliff purely as a side effect of when pass 2 happened to
# trigger. Caught by chasing down a residual jump this fix's own boundary
# sweep found before `seeds` was corrected to `list(result)`.


def test_low_saturation_single_anchor_never_uses_pass1_output_as_a_seed():
    # A single near-grey anchor (S ~= 0.028) has only one real axis to
    # separate colours on (lightness — see the "park this" note in the
    # dev report: an achromatic-ish single anchor genuinely caps out well
    # short of a large `count`, since it has nothing else to draw from).
    # Requesting far more colours than that axis can supply forces pass 2
    # to run out of pass-1-only material and, with the aliasing bug,
    # cascade into treating its own already-synthesised (moderately
    # saturated) output as further seeds — each independently clearing
    # SATURATION_RAMP_END and manufacturing an increasingly saturated
    # colour with no connection to the actual (near-grey) theme colour.
    # Fixed: `synthesize` honestly returns fewer than requested rather than
    # inventing saturated colours to pad the count out.
    seed = (120, 120, 127)
    assert palette._saturation(seed) < 0.03
    result = palette.synthesize({}, 17, base=seed)
    assert len(result) < 17, "should honestly cap out, not manufacture extra saturated colours"
    for c in result:
        assert palette._saturation(c) < 0.25, (c, palette._saturation(c))
