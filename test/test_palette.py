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


def test_full_palette_theme_is_returned_unchanged_by_synthesis_itself():
    # The no-regression case: a theme defining all six named colours must
    # produce exactly those, in PALETTE_NAMES order, untouched by synthesis.
    #
    # NOTE — scope, deliberately narrowed: this asserts `palette.synthesize`'s
    # own contract, one stage of the pipeline, not what finally reaches
    # the hardware. A later, separate stage (`render._led_gamut_adjust`,
    # applied once at the actual point of emission) may still lift a
    # verbatim colour's saturation — these exact bytes read as washed-out
    # pink-white on an LED (see FULL_COLORS' `red`/`green`/`magenta`, all
    # HSV-desaturated pastels). That is the one deliberate relaxation in
    # this whole change, and it is intentionally *not* tested here — see
    # test_render.py's
    # `test_palette_mode_preserves_hue_of_a_full_named_theme_even_though_bytes_change`
    # for the contract that now actually holds end-to-end: hue preserved,
    # not bytes.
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


# -- shared "walk a ladder nearest-to-seed first" helper --------------------
#
# `palette._rungs_by_proximity` (this module's own [MIN_LIGHTNESS,
# MAX_LIGHTNESS] tonal ladder) and `render._lightness_candidates_by_proximity`
# (the post-gamut respacing ladder, over [LED_MIN_LIGHTNESS,
# LED_MAX_LIGHTNESS]) both walk a fixed set of lightness values
# nearest-to-seed first. Same strategy, two different ladders — this is the
# shared primitive both build on.


def test_lightness_ladder_by_proximity_orders_nearest_first():
    ladder = (0.1, 0.3, 0.5, 0.7, 0.9)
    assert palette.lightness_ladder_by_proximity(0.52, ladder) == [
        0.5, 0.7, 0.3, 0.9, 0.1,
    ]


def test_lightness_ladder_by_proximity_seed_on_a_rung_puts_it_first():
    ladder = (0.1, 0.3, 0.5, 0.7, 0.9)
    assert palette.lightness_ladder_by_proximity(0.5, ladder)[0] == 0.5


def test_lightness_ladder_by_proximity_returns_every_rung_exactly_once():
    ladder = (0.1, 0.3, 0.5, 0.7, 0.9)
    result = palette.lightness_ladder_by_proximity(0.42, ladder)
    assert sorted(result) == sorted(ladder)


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


# NOTE: `test_blackgold_output_still_satisfies_every_required_property` is
# redefined further down this file (anchor-rebalancing section) with updated
# properties — the accent now appears exactly once as a highlight rather
# than leading the palette. See that definition for the current contract.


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
    # Supplementary, not primary — see the Blackgold test above. Same set of
    # colours as before the foreground-gate continuity fix, just reordered
    # (foreground is now tried first, since it's no longer excluded from
    # `_dominant_seeds` below DOMINANT_SATURATION_THRESHOLD — see
    # `test_vivid_blue_foreground_is_included_as_a_low_trust_seed`).
    assert result == [
        (245, 245, 240), (50, 152, 250), (105, 173, 238),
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


# -- anchor rebalancing: foreground/background carry the theme, accent is ---
# -- a highlight, for the sparse-theme path --------------------------------
#
# Previously `base` (accent, reinforced by `keyboard.rgb`) was seeded first
# and its own tonal ladder was exhausted before any other anchor got a
# look-in, so a sparse theme's palette read as "shades of the accent" no
# matter what else the theme defined — five of Sunkissed's six slots were
# teal despite Sunkissed being "mostly brown and light yellow". `background`
# was also excluded entirely as a source, even though it frequently carries
# the theme's actual dominant hue (just at a too-dark lightness for an LED).
#
# The fix: `foreground` and (when its hue is trustworthy) a lightness-lifted
# `background` become the palette's dominant character, balanced against
# each other; `accent`/`base` becomes a highlight capped to roughly one slot
# (two at most). When neither foreground nor background has a trustworthy
# hue, this falls back to the pre-existing accent-led behaviour untouched
# (see DOMINANT_SATURATION_THRESHOLD below) — Blackgold's `background` and
# the vivid-blue fixture's near-white `foreground` both exercise that
# fallback.

SUNKISSED_COLORS = {
    "accent": "#4a8e8f",
    "foreground": "#f0d9b5",
    "background": "#2d2013",
}
SUNKISSED_ACCENT = (0x4A, 0x8E, 0x8F)


def _hue_family(color: palette.Color, reference_hue: float, tolerance: float = 25) -> bool:
    """Whether `color` reads as the same hue family as `reference_hue`.

    Anything below 0.1 saturation is excluded — that's noise-floor territory
    (achromatic-ramp variants of a barely-chromatic seed), not a real hue.
    Deliberately looser than MIN_SATURATION (0.35): a theme's own anchors
    can legitimately sit below that (e.g. Sunkissed's accent, S~0.32) while
    still being a real, nameable hue — MIN_SATURATION is a floor for
    *synthesised variants*, not a bar for "is this colour's hue real" (see
    the vivid-blue fixture's near-white foreground, S~0.20, which the
    existing tests already treat as noise — a case this looser 0.1 still
    correctly excludes).
    """
    if palette._saturation(color) < 0.1:
        return False
    hue = palette._hue_degrees(color)
    delta = min(abs(hue - reference_hue), 360 - abs(hue - reference_hue))
    return delta <= tolerance


def test_sunkissed_shape_is_brown_cream_majority_with_one_accent_slot():
    # The user-approved target for Sunkissed: a majority of brown/tan/cream
    # (foreground + lifted-background family) and exactly one teal
    # (accent-family) highlight — not five of six slots reading as accent.
    result = palette.synthesize(SUNKISSED_COLORS, 6, base=SUNKISSED_ACCENT)
    assert len(result) == 6
    assert len(set(result)) == 6, result

    accent_hue = palette._hue_degrees(SUNKISSED_ACCENT)
    accent_slots = [c for c in result if _hue_family(c, accent_hue)]
    assert len(accent_slots) == 1, (accent_slots, result)

    # foreground (~37 degrees) and background (~30 degrees) are close
    # enough in hue that a single "warm brown/cream" band covers both.
    warm_slots = [c for c in result if _hue_family(c, 33, tolerance=25)]
    assert len(warm_slots) >= 4, (warm_slots, result)

    for c in result:
        assert palette._lightness(c) >= palette.MIN_LIGHTNESS, c


def test_sunkissed_background_and_foreground_both_contribute_not_just_one():
    # "Balanced between the foreground family and the lifted-background
    # family" — neither seed should get piled on to the exclusion of the
    # other. Foreground hue ~37deg, background hue ~30deg: close enough that
    # a single family check can't tell them apart, so check lightness/
    # saturation fingerprints instead — foreground is pale (L high), the
    # lifted background is a mid-tone (its own hue/saturation preserved,
    # lightness raised, not washed out to foreground's paleness).
    result = palette.synthesize(SUNKISSED_COLORS, 6, base=SUNKISSED_ACCENT)
    non_accent = [
        c for c in result if not _hue_family(c, palette._hue_degrees(SUNKISSED_ACCENT))
    ]
    assert len(non_accent) == 5
    pale = [c for c in non_accent if palette._lightness(c) >= 0.65]
    mid_tone = [c for c in non_accent if palette._lightness(c) < 0.65]
    assert len(pale) >= 1, non_accent
    assert len(mid_tone) >= 1, non_accent


def test_lifted_background_never_at_its_own_raw_dark_lightness():
    raw_background = (0x2D, 0x20, 0x13)
    raw_lightness = palette._lightness(raw_background)
    result = palette.synthesize(SUNKISSED_COLORS, 6, base=SUNKISSED_ACCENT)
    for c in result:
        assert abs(palette._lightness(c) - raw_lightness) > 0.05, (c, raw_lightness)


def test_lift_background_preserves_hue_and_saturation_but_raises_lightness():
    # Tolerances here account for 8-bit RGB rounding in the HLS round-trip,
    # not exactness in real-number HLS space.
    raw_background = (0x2D, 0x20, 0x13)
    h, l, s = palette._hls(raw_background)
    lifted = palette._lift_background(raw_background)
    lh, ll, ls = palette._hls(lifted)
    assert abs(lh - h) < 0.01
    assert abs(ls - s) < 0.01
    assert ll > l
    assert palette._is_lit(lifted)


def test_lift_background_leaves_an_already_lit_background_unchanged():
    # A background that's already comfortably lit shouldn't be pushed any
    # lighter — lifting only rescues a too-dark background, it doesn't
    # impose a fixed target lightness on every background.
    already_lit = (0xBA, 0x8C, 0x5E)  # L ~0.55, well above the lift target
    assert palette._lightness(already_lit) > palette.BACKGROUND_LIFT_LIGHTNESS
    assert palette._lift_background(already_lit) == already_lit


# -- Blackgold: background unusable, foreground carries it, accent is a ----
# -- highlight (not the other way around) -----------------------------------
#
# Blackgold's background (#0D0D0D) is essentially black — hue is
# mathematically undefined at zero saturation, and lifting it would inject
# grey into an otherwise-correct gold palette. Per the user: "if one is
# black, just use the other colour" — the *foreground* (`#ebdbb2`,
# cream-gold) should carry the palette's majority, with the accent
# (`#6E6A58`, khaki) appearing as a single highlight, the same structural
# shape as Sunkissed just with a different colour playing the dominant role.


def test_blackgold_background_is_not_used_as_a_hue_source():
    near_black = (0x0D, 0x0D, 0x0D)
    result = palette.synthesize(SPARSE_COLORS, 6, base=BLACKGOLD_ACCENT)
    assert near_black not in result
    for c in result:
        # No greys: every colour has real chroma (R/G/B not all equal).
        assert max(c) - min(c) > 0, c


def test_blackgold_foreground_carries_the_palette_accent_is_the_highlight():
    result = palette.synthesize(SPARSE_COLORS, 6, base=BLACKGOLD_ACCENT)
    assert len(result) == 6
    assert len(set(result)) == 6, result

    accent_hue = palette._hue_degrees(BLACKGOLD_ACCENT)
    foreground_hue = palette._hue_degrees(BLACKGOLD_FOREGROUND)

    # Accent and foreground are only ~6 degrees apart in hue, so instead of
    # a hue-family split, use lightness/verbatim identity: the accent should
    # appear exactly once (the highlight), and the foreground-derived
    # majority should dominate the rest.
    assert result.count(BLACKGOLD_ACCENT) == 1, result
    assert BLACKGOLD_FOREGROUND in result

    gold_slots = [c for c in result if _hue_family(c, foreground_hue)]
    assert len(gold_slots) >= 4, (gold_slots, result)
    for c in result:
        assert palette._lightness(c) >= palette.MIN_LIGHTNESS, c


def test_blackgold_output_still_satisfies_every_required_property():
    # Property-first, not byte-pinned (see the identical note on the
    # vivid-blue test below): a gold-led family spread, six mutually
    # distinct colours, nothing reading as off, and the khaki accent
    # appearing exactly once as the highlight rather than leading.
    result = palette.synthesize(SPARSE_COLORS, 6, base=BLACKGOLD_ACCENT)
    assert len(result) == 6
    assert len(set(result)) == 6, result
    foreground_hue = palette._hue_degrees(BLACKGOLD_FOREGROUND)
    for c in result:
        assert palette._lightness(c) >= palette.MIN_LIGHTNESS, c
        assert max(c) - min(c) > 0, c  # no greys
    assert result.count(BLACKGOLD_ACCENT) == 1
    gold_slots = [c for c in result if _hue_family(c, foreground_hue)]
    assert len(gold_slots) >= 4, (gold_slots, result)
    for i, a in enumerate(result):
        for b in result[i + 1:]:
            assert palette.distance(a, b) >= palette.MIN_DISTANCE, (a, b)


# -- a theme where both background and accent are saturated: balance, -------
# -- don't let either dominate ----------------------------------------------


def test_saturated_background_and_saturated_accent_balance():
    # accent: vivid red (S~0.63). background: vivid blue (S~0.61). No
    # foreground key at all, so background alone carries the dominant
    # family — the accent must still be capped to a highlight, not allowed
    # to dominate just because it's just as saturated as the background.
    colors = {"accent": "#c0392b", "background": "#1a2a6c"}
    accent_color = (0xC0, 0x39, 0x2B)
    result = palette.synthesize(colors, 6, base=accent_color)
    assert len(result) == 6
    assert len(set(result)) == 6, result

    accent_hue = palette._hue_degrees(accent_color)
    bg_hue = palette._hue_degrees((0x1A, 0x2A, 0x6C))
    accent_slots = [c for c in result if _hue_family(c, accent_hue)]
    bg_slots = [c for c in result if _hue_family(c, bg_hue)]
    assert 1 <= len(accent_slots) <= 2, (accent_slots, result)
    assert len(bg_slots) >= 4, (bg_slots, result)
    for c in result:
        assert palette._lightness(c) >= palette.MIN_LIGHTNESS, c


# -- Critical fix: the two-seed fill must actually split, not hand ----------
# -- everything to whichever seed the weight formula was miscalibrated ------
# -- toward -------------------------------------------------------------
#
# `_background_balance_weight`'s ramp used to be documented as reaching "1
# (an even split)" and fed straight to `_weighted_round_robin_variants` as
# `secondary_weight` — whose actual contract is "this fraction goes
# entirely to the secondary seed". So a fully-trusted background got 100%
# of the fill, 0% from foreground: any ordinary background (S>=0.40) piled
# every fill slot onto itself, the exact "one seed takes everything"
# anti-pattern this module exists to eliminate, just relocated from accent
# to background. Sunkissed's own background (S~0.41) hit this and only
# looked balanced because its foreground/background hues are ~7 degrees
# apart — not distinguishable enough for a by-eye check to catch it.
# `_hue_trust`-proportional splitting fixes it: at full trust on both
# sides, each seed's share is trust/(trust+trust) = 0.5, a true even split.


def test_two_seed_fill_splits_between_families_when_hues_are_distinguishable():
    # accent red, foreground green, background blue — three genuinely
    # distinguishable hues, so a miscalibrated weight that hands the fill
    # entirely to one seed is visible in the family counts, unlike
    # Sunkissed's close foreground/background hues.
    colors = {"accent": "#c0392b", "foreground": "#2ecc71", "background": "#1a2a6c"}
    accent_color = (0xC0, 0x39, 0x2B)
    foreground_color = (0x2E, 0xCC, 0x71)
    background_color = (0x1A, 0x2A, 0x6C)
    result = palette.synthesize(colors, 6, base=accent_color)
    assert len(result) == 6
    assert len(set(result)) == 6, result

    accent_hue = palette._hue_degrees(accent_color)
    fg_hue = palette._hue_degrees(foreground_color)
    bg_hue = palette._hue_degrees(background_color)
    accent_slots = [c for c in result if _hue_family(c, accent_hue)]
    fg_slots = [c for c in result if _hue_family(c, fg_hue)]
    bg_slots = [c for c in result if _hue_family(c, bg_hue)]

    assert len(accent_slots) == 1, (accent_slots, result)
    # Both families get a comparable share of the fill — neither one
    # collapses to just its own verbatim seed while the other takes
    # everything else (the bug: fg_slots == 1, bg_slots == 4).
    assert len(fg_slots) >= 2, (fg_slots, result)
    assert len(bg_slots) >= 2, (bg_slots, result)
    for c in result:
        assert palette._lightness(c) >= palette.MIN_LIGHTNESS, c


# -- Critical fix: foreground's own gate must not be an un-smoothed cliff --
#
# `foreground` participation used to be hard-gated at
# DOMINANT_SATURATION_THRESHOLD exactly like background's still is. Unlike
# background, foreground has no non-negotiable "must never contribute"
# rule (see `_dominant_seeds`'s docstring) — so gating it the same way just
# meant a theme with only `accent` + a borderline-saturation `foreground`
# (no usable background — an ordinary shape, not a constructed edge case)
# flipped between two structurally different algorithms right at the gate:
# accent-led fallback below it, foreground-led synthesis above it, with
# nothing in between. Measured: a ~0.01 saturation change (a handful of
# 8-bit units, imperceptible) inverted which family held the majority (5
# accent : 1 foreground on one side of the gate, 1 : 5 on the other).


def test_no_abrupt_family_flip_around_the_foreground_dominant_threshold():
    # Sweep foreground saturation through a window straddling
    # DOMINANT_SATURATION_THRESHOLD (0.35), accent/hue/lightness held fixed,
    # no background at all. The accent-family slot count must change
    # gradually across the gate, not invert in a single small step.
    hue, lightness = 200 / 360, 0.5
    accent_color = (0xC0, 0x39, 0x2B)
    accent_hue = palette._hue_degrees(accent_color)
    previous_seed = None
    previous_count = None
    for i in range(300, 401):  # saturation 0.300 .. 0.400, brackets the gate
        s = i / 1000
        r, g, b = colorsys.hls_to_rgb(hue, lightness, s)
        fg = (round(r * 255), round(g * 255), round(b * 255))
        if fg == previous_seed:
            continue  # 8-bit rounding can repeat a seed; not a real step
        colors = {"accent": "#c0392b", "foreground": "#%02x%02x%02x" % fg}
        result = palette.synthesize(colors, 6, base=accent_color)
        count = len([c for c in result if _hue_family(c, accent_hue)])
        if previous_count is not None:
            assert abs(count - previous_count) <= 2, (i, s, count, previous_count)
        previous_seed, previous_count = fg, count


# -- background's participation gate is hard; foreground's is not ---------
#
# `background` must never contribute a hue below DOMINANT_SATURATION_THRESHOLD
# — that's the non-negotiable Blackgold rule (see
# test_blackgold_background_is_not_used_as_a_hue_source below). `foreground`
# has no such hard exclusion: it always participates as a candidate seed
# when present and lit, and its *influence* over the fill is instead
# continuous via `_hue_trust` (see test_no_abrupt_family_flip_around_the_
# foreground_dominant_threshold below) — a hard exclusion there reproduced
# the exact cliff this whole mechanism exists to close.


def test_dominant_seeds_excludes_low_saturation_background_but_not_foreground():
    fg_seed, bg_seed = palette._dominant_seeds(
        {"foreground": "#dddddd", "background": "#111112"}
    )
    assert fg_seed == (0xDD, 0xDD, 0xDD)
    assert bg_seed is None


def test_dominant_seeds_includes_saturated_background_lifted():
    fg_seed, bg_seed = palette._dominant_seeds(SUNKISSED_COLORS)
    assert fg_seed == (0xF0, 0xD9, 0xB5)
    assert bg_seed is not None
    assert palette._is_lit(bg_seed)
    raw_h, _, raw_s = palette._hls((0x2D, 0x20, 0x13))
    lifted_h, _, lifted_s = palette._hls(bg_seed)
    assert abs(lifted_h - raw_h) < 0.01
    assert abs(lifted_s - raw_s) < 0.01


def test_vivid_blue_foreground_is_included_as_a_low_trust_seed():
    # The existing regression-test shape (accent + near-white foreground, no
    # background): the near-white foreground (S~0.20) is still a candidate
    # seed — it's kept verbatim, same as always — but it carries zero
    # `_hue_trust` (below DOMINANT_SATURATION_THRESHOLD), so it contributes
    # none of the *fill* slots, leaving this theme's synthesis
    # property-equivalent to the pre-existing accent-led behaviour (see
    # test_vivid_blue_output_still_satisfies_every_required_property).
    fg_seed, bg_seed = palette._dominant_seeds(
        {"accent": "#3298fa", "foreground": "#f5f5f0"}
    )
    assert fg_seed == (0xF5, 0xF5, 0xF0)
    assert bg_seed is None
    assert palette._hue_trust(palette._saturation(fg_seed)) == 0.0


# -- no cliff at the dominant-seed saturation gate --------------------------


def test_no_abrupt_jump_in_background_family_presence_around_the_gate():
    # Sweep background saturation through a window straddling
    # DOMINANT_SATURATION_THRESHOLD, foreground/hue/lightness held fixed.
    # The count of background-family slots in the result must not jump by
    # more than a couple of slots between adjacent (small) saturation
    # steps — ruling out an instant 0-to-majority cliff right at the gate.
    hue, lightness = 220 / 360, 0.30
    previous_count = None
    for i in range(30, 46):  # saturation 0.30 .. 0.45, brackets the gate (0.35)
        s = i / 100
        r, g, b = colorsys.hls_to_rgb(hue, lightness, s)
        bg = (round(r * 255), round(g * 255), round(b * 255))
        colors = {"accent": "#c0392b", "background": "#%02x%02x%02x" % bg}
        result = palette.synthesize(colors, 6, base=(0xC0, 0x39, 0x2B))
        bg_hue = palette._hue_degrees(bg)
        count = len([c for c in result if _hue_family(c, bg_hue)])
        if previous_count is not None:
            assert abs(count - previous_count) <= 2, (i, s, count, previous_count)
        previous_count = count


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
