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
        # R meaningfully higher than G/B; a pure grey has all three channels
        # identical — exactly 0, not just close, since hue is mathematically
        # ignored by colorsys.hls_to_rgb whenever saturation is exactly 0.
        assert max(c) - min(c) == 0, c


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


def test_blackgold_output_still_satisfies_every_required_property():
    # Property-first, not byte-pinned: exact hex values here are not a
    # contract (they legitimately shift when the ladder/ramp is retuned —
    # see the single-ladder collapse below). What must hold is what a
    # person looking at the keyboard would judge: a gold/khaki family
    # spread, six mutually distinct colours, nothing reading as off.
    result = palette.synthesize(SPARSE_COLORS, 6, base=BLACKGOLD_ACCENT)
    assert len(result) == 6
    assert len(set(result)) == 6, result
    for c in result:
        assert palette._lightness(c) >= palette.MIN_LIGHTNESS, c
        hue = palette._hue_degrees(c)
        delta = min(abs(hue - 46), 360 - abs(hue - 46))
        assert delta <= 25, (c, hue)  # gold/khaki family, not purple/green/blue/red
    for i, a in enumerate(result):
        for b in result[i + 1:]:
            assert palette.distance(a, b) >= palette.MIN_DISTANCE, (a, b)
    # Supplementary, not primary: today's actual output, so a future retune
    # that silently breaks one of the properties above still shows up as a
    # diff here even if it happens not to violate that specific assertion.
    assert result == [
        (110, 106, 88), (235, 219, 178), (139, 126, 67),
        (170, 154, 82), (93, 84, 45), (186, 172, 111),
    ], "supplementary snapshot — a change here is fine iff the properties above still pass"


def test_vivid_blue_output_still_satisfies_every_required_property():
    colors = {"accent": "#3298fa", "foreground": "#f5f5f0"}
    accent_color = (0x32, 0x98, 0xFA)
    result = palette.synthesize(colors, 6, base=accent_color)
    accent_hue = palette._hue_degrees(accent_color)
    assert len(result) == 6
    assert len(set(result)) == 6, result
    for c in result:
        assert palette._lightness(c) >= palette.MIN_LIGHTNESS, c
        if palette._saturation(c) < palette.MIN_SATURATION:
            continue  # verbatim low-chroma anchor (near-white foreground) — hue is noise
        hue = palette._hue_degrees(c)
        delta = min(abs(hue - accent_hue), 360 - abs(hue - accent_hue))
        assert delta <= 25, (c, hue, accent_hue)  # blue family
    for i, a in enumerate(result):
        for b in result[i + 1:]:
            assert palette.distance(a, b) >= palette.MIN_DISTANCE, (a, b)
    # Supplementary, not primary — see the Blackgold test above.
    assert result == [
        (50, 152, 250), (245, 245, 240), (105, 173, 238),
        (0, 128, 251), (141, 195, 247), (0, 105, 206),
    ], "supplementary snapshot — a change here is fine iff the properties above still pass"


# -- no cliff at the saturation-ramp / lightness-ladder boundary ----------
#
# Two distinct defects lived at SATURATION_RAMP_END before this pair of
# fixes, both now closed:
#
# 1. A *flat* MIN_SATURATION floor made a seed's own saturation irrelevant
#    below it: (118,118,130) S=0.0484 and (118,118,131) S=0.0522 — real
#    8-bit colours one RGB unit apart, straddling the old hard
#    achromatic/chromatic threshold (0.05) — synthesised a pure grey
#    ladder and a fully-saturated blue ladder respectively. Fixed by
#    `_saturation_floor`'s continuous ramp.
# 2. Once saturation was continuous, a *second*, subtler cliff remained:
#    two differently-sized lightness ladders (6 rungs above
#    SATURATION_RAMP_END, a finer one below) meant the *candidate pool*
#    itself still switched wholesale at the boundary, so the greedy
#    nearest-distinct-candidate search could still land on an unrelated
#    specific colour on either side (redmean distance up to ~363 measured
#    between corresponding slots). Fixed by collapsing to one shared
#    16-rung ladder for every seed — there is no longer a candidate-pool
#    boundary to switch across.
#
# These assert the *per-slot* property (every output colour, not just
# their mean saturation, stays close between adjacent inputs), which is
# what would have caught defect 2 — a mean-saturation check is blind to it,
# since per-slot lightness swings can cancel in the average.
#
# Both tests are scoped to *the boundary itself* (SATURATION_RAMP_END and
# its immediate neighbourhood), not an unbounded claim that no two RGB
# colours anywhere ever produce different output: the underlying
# nearest-distinct-candidate search is a greedy, threshold-based selection
# over a discrete rung grid, and — independently of these two fixes, and
# present since before either of them — a seed landing near the exact
# midpoint between two candidate rungs can still flip which specific rung
# gets picked first. That's a real, separate, pre-existing property of the
# search strategy (confirmed present at the *original* 6-rung ladder too,
# with comparable magnitude, scattered unpredictably through hue/lightness/
# saturation space rather than concentrated at any specific, nameable
# threshold a real theme would predictably land near) — out of scope here.


def test_reviewers_boundary_seeds_no_longer_produce_a_per_slot_jump():
    # The exact pair independent review demonstrated the ladder-switch
    # cliff with — per-slot distance, not mean saturation (which was blind
    # to it, since per-slot lightness swings cancelled in the average).
    low, high = (112, 112, 136), (111, 111, 136)
    result_low = palette.synthesize({}, 6, base=low)
    result_high = palette.synthesize({}, 6, base=high)
    # Before this fix: up to ~363 (measured directly — a slot moving from
    # dark navy to pale blue). A one-RGB-unit input change must not move
    # any single output slot anywhere near that.
    worst = max(palette.distance(a, b) for a, b in zip(result_low, result_high))
    assert worst < 50, (worst, result_low, result_high)


def test_no_per_slot_jump_immediately_around_the_saturation_ramp_boundary():
    # Walk saturation through a window straddling SATURATION_RAMP_END, at
    # the reviewer's reported hue/lightness, and require every per-slot
    # redmean distance between consecutive *distinct* seeds (8-bit rounding
    # can make adjacent target saturations land on the same actual seed —
    # skip those, they're not a real transition) to stay small. This is
    # the assertion that would have caught the ladder-switch cliff: it
    # would show up as a huge jump exactly at SATURATION_RAMP_END.
    seed_ref = (112, 112, 136)
    hue, lightness, _ = palette._hls(seed_ref)
    previous_seed = None
    previous_result = None
    for i in range(70, 130):  # saturation 0.070 .. 0.130 — brackets 0.10
        s = i * 0.001
        r, g, b = colorsys.hls_to_rgb(hue, lightness, s)
        seed = (round(r * 255), round(g * 255), round(b * 255))
        if seed == previous_seed:
            continue
        result = palette.synthesize({}, 6, base=seed)
        assert len(result) == 6 and len(set(result)) == 6, seed
        if previous_result is not None:
            worst = max(palette.distance(a, b) for a, b in zip(previous_result, result))
            assert worst < 50, (i, seed, previous_seed, worst)
        previous_seed, previous_result = seed, result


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
