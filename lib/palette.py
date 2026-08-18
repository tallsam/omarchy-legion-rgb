"""Synthesises a visually distinct N-colour palette for a theme.

Multi-colour modes (`palette`, `effect`) need several *different* colours to
read as anything other than a single flat colour. Every stock Omarchy theme
defines a full six-colour named palette (`red`..`magenta`), but many
user-installed themes define only a handful of "semantic" colours (`accent`,
`foreground`, `background`, ...). The previous behaviour fell back to a
single shared default for every missing name, which collapses every
multi-colour mode to one flat colour on those themes — e.g. Blackgold, which
defines only `accent`, `foreground` and `background`.

This module derives a spread of colours from whatever anchors the theme
*does* define, synthesising the rest. The primary axis is tonal — walking
lightness and saturation while keeping hue essentially fixed — because the
goal is "recognisably the theme, with visible variation", not maximum
pairwise distance: a khaki theme's keyboard should read as shades of khaki,
not a rainbow. Hue is only nudged, in small last-resort steps, when tonal
variation alone can't find enough separation (e.g. a single very dark or
very desaturated anchor with nothing else to draw from).

`foreground` and `background` carry a theme's actual character — `accent`
is meant to be a small highlight in the source UI, not the theme itself —
so those two, not `accent`, are the primary synthesis seeds (see
`_dominant_seeds`), balanced against each other with `accent`/`base` capped
to a one-slot highlight. `background` is usually too dark to use verbatim
(a near-black LED reads as "off"), so it's lifted into a visible lightness
band first, preserving its hue and saturation (see `_lift_background`).
How much either anchor actually influences the result is continuous, not a
switch: `_hue_trust` ramps an anchor's influence in as its saturation
clears DOMINANT_SATURATION_THRESHOLD, rather than flipping it from "unused"
to "fully used" at a single point — see `_synthesize_dominant`. The one
hard exception is `background`'s *participation* — a near-black background
like Blackgold's is excluded outright, never even barely-weighted, or it
would inject grey; `foreground` has no such exclusion, since a genuinely
achromatic foreground is a much rarer real-world case and its low trust
already keeps its influence negligible. When neither foreground nor
background is defined at all, synthesis falls back to the original
accent-led behaviour below.
"""

import colorsys
import math
from collections.abc import Sequence

from . import theme

Color = tuple[int, int, int]

# Theme's named colours, in a fixed rainbow-ish order so a multi-colour
# effect reads as deliberate rather than shuffled.
PALETTE_NAMES = ("red", "yellow", "green", "cyan", "blue", "magenta")

# Other theme anchors to draw distinct colours from, after the named
# palette, in preference order. This is the *fallback* path only — see
# `_dominant_seeds` below for the primary path, which treats `foreground`
# and a lightness-lifted `background` as the palette's dominant character
# and `accent`/`base` as a one-slot highlight. This fallback list (and the
# accent-led synthesis it feeds) is reached only when neither `foreground`
# nor `background` has a trustworthy hue to draw from — e.g. Blackgold's
# near-black background, or a theme with no foreground/background at all.
ANCHOR_NAMES = ("accent", "foreground", "muted", "selection", "bright_foreground", "light_foreground")

# Redmean colour distance (see https://www.compuphase.com/cmetric.htm) below
# which two colours are treated as "the same colour" rather than "different
# but related". It is a cheap, dependency-free approximation of perceptual
# difference — weighting the RGB channels by how sensitive human vision is
# to them — that ranges roughly 0-765 for 8-bit RGB.
#
# 60 is calibrated against the approved preview for a tonal Blackgold
# palette (accent #6E6A58, plus five lightness/saturation steps of
# accent/foreground, all within a ~6-degree hue band) — its closest pair
# scores ~67.6, and every pair must clear MIN_DISTANCE for that shape of
# palette to be accepted at all. A same-hue tonal step is legitimately
# closer than a hue-rotated one and still reads as a distinct band on the
# keyboard; a threshold calibrated for hue-spread synthesis (90) rejects
# exactly the palettes this module is now meant to produce.
MIN_DISTANCE = 60

# HLS lightness below which a colour reads as an "off" LED rather than a lit
# one, and the ceiling above which it washes out toward white. Applied to
# every anchor and synthesised variant via `_is_lit`.
MIN_LIGHTNESS = 0.18
MAX_LIGHTNESS = 0.85

# Saturation floor below which a colour reads as greyscale rather than a hue.
# Every synthesised variant's saturation is pulled toward at least this, via
# a *continuous ramp* (SATURATION_RAMP_END below), not applied flat. Anchors
# used *verbatim* are still trusted as-is regardless of this floor (a
# low-chroma theme colour is kept, not rejected) — but this value is also
# reused as DOMINANT_SATURATION_THRESHOLD below, which *does* gate whether
# an anchor's hue is trusted as a synthesis *source* (as opposed to being
# kept verbatim). Those are different questions: "is this colour's own hue
# meaningful enough to draw a whole family of variants from" is a higher bar
# than "is this colour worth keeping as one slot".
MIN_SATURATION = 0.35

# A variant's saturation floor ramps from 0 (at seed S=0, so a grey seed's
# variants stay grey — see `_saturation_floor`) up to MIN_SATURATION (at
# seed S>=SATURATION_RAMP_END, and flat at MIN_SATURATION beyond). A *flat*
# MIN_SATURATION floor — applied the same regardless of how saturated the
# seed actually was — is what used to make a seed's own saturation
# irrelevant below the floor: two real 8-bit colours one RGB unit apart,
# e.g. (118,118,130) S=0.0484 and (118,118,131) S=0.0522, straddling the
# old hard achromatic/chromatic threshold (0.05), synthesised a pure grey
# ladder and a fully-saturated blue ladder respectively — a discontinuity
# in output for an imperceptible change in input. The ramp fixes that: a
# nearly-grey seed's variants stay nearly grey, and only a meaningfully
# chromatic seed gets the full floor.
#
# 0.10 keeps this comfortably below Blackgold's accent saturation (~0.111):
# once a seed's saturation reaches SATURATION_RAMP_END, the floor reduces
# to exactly MIN_SATURATION regardless of how far above it sits, so this
# reproduces the pre-ramp flat-floor value exactly for any meaningfully
# chromatic seed — including both Blackgold's and vivid-blue's anchors.
#
# This ramp is not superseded by `render._led_gamut_adjust`'s own saturation
# floor at the point of emission — the two solve different problems.
# `_led_gamut_adjust` exempts achromatic colours outright (a grey has no hue
# to preserve, so it's returned untouched — see its docstring); it is this
# module's own ramp, here, that is the only thing standing between a
# near-grey seed and an invented hue, both for that untouched greyscale
# output and, independently, for the pre-gamut MIN_DISTANCE search every
# seed goes through regardless of how it's later gamut-mapped.
SATURATION_RAMP_END = 0.10

# Absolute lightness rungs a variant is placed on, evenly spaced across
# [MIN_LIGHTNESS, MAX_LIGHTNESS] and shared by *every* seed regardless of
# saturation — see `_rungs_by_proximity`. These are absolute targets, not
# deltas from the seed's own lightness: a delta-based walk (seed lightness
# +/- a step, clamped into range) collapses multiple steps onto the same
# clamped value whenever the seed sits near either end of the range — e.g.
# several "darker" steps from an already-dark seed all clamp to
# MIN_LIGHTNESS and become the same colour. Fixed rungs can't collide that
# way regardless of the seed.
#
# An earlier version of this module used two differently-sized ladders —
# 6 rungs for a "meaningfully chromatic" seed, a finer one only for a
# seed inside the ramp zone above — switching between them at
# SATURATION_RAMP_END. Saturation itself was continuous across that
# boundary, but the *candidate pool* wasn't: two seeds one RGB unit apart
# straddling the boundary could end up choosing from entirely different
# rung sets, and the greedy nearest-distinct-candidate search could land
# on a very different specific colour on either side (redmean distance
# up to ~363 measured between corresponding slots — a real, if smaller,
# instance of the same "manufactures an unrelated colour from a
# near-identical seed" defect class the ramp itself was built to fix,
# just relocated to the ladder-selection boundary instead of the
# saturation-floor one). A single shared ladder removes that boundary
# entirely: every seed picks from the same 16 rungs, so there is no
# candidate-pool switch to jump across in the first place.
#
# 16 was chosen because it's the smallest count that eliminates
# distinctness-check failures for a low-saturation single-anchor theme,
# where chroma-based separation is weak and lightness carries almost all
# of it (fuzz-tested: 6 rungs failed on hundreds of trials in that zone,
# 8-12 still failed on dozens; 16 and above showed 0 failures across
# 15,000+ trials — see test/test_palette.py). It also happened to produce
# the *smallest* worst-case redmean jump from a random one-unit RGB
# perturbation among every rung count tried (6 through 32) in an
# unrelated, pre-existing instability described below.
_RUNG_COUNT = 16
_LIGHTNESS_RUNGS = tuple(
    MIN_LIGHTNESS + (MAX_LIGHTNESS - MIN_LIGHTNESS) * i / (_RUNG_COUNT - 1)
    for i in range(_RUNG_COUNT)
)

# Why this ladder still spans the full [MIN_LIGHTNESS, MAX_LIGHTNESS] range
# rather than the narrower band `render._led_gamut_adjust` clamps a
# *chromatic* colour's lightness into ([LED_MIN_LIGHTNESS, LED_MAX_LIGHTNESS]
# — see lib/render.py's hardware-calibration comment): this module's
# distinctness search runs *before* that clamp, on two kinds of seed the
# clamp treats very differently.
#
# For an achromatic seed, `_led_gamut_adjust` is a no-op by design (see its
# docstring) — a grey's own lightness reaches the hardware unclamped, so the
# full range is the *only* space this search has to separate greys in, and
# narrowing it directly narrows what a greyscale theme's keyboard can show.
# For a chromatic seed, the clamp does apply downstream, but
# `render._adjust_and_respace` already re-derives distinctness a second time
# inside the actual post-gamut band once every colour is chosen (using its
# own copy of this same nearest-to-seed walk — see
# `lightness_ladder_by_proximity` — over the LED band instead of this one).
# So narrowing *this* ladder to match the LED band wouldn't gain anything for
# chromatic colours (the real post-gamut distinctness guarantee already
# lives in render.py), while actively breaking the achromatic case above and
# reintroducing the low-saturation-anchor distinctness failures the fuzz
# testing above was run to eliminate.


# Saturation offsets layered onto each lightness rung, small enough that
# "distinct band" still reads as "same colour, different shade" rather than
# a different colour entirely.
#
# The *value* these deltas produce mostly does not survive to hardware for a
# meaningfully chromatic colour: `render._led_gamut_adjust` pins a chromatic
# colour's saturation near LED_SATURATION regardless of what this module
# chose. But the deltas are not dead weight — they still change which
# *specific lightness rung* the greedy nearest-distinct-candidate search in
# `synthesize`/`_synthesize_dominant` lands on (a candidate's pre-gamut
# distance from already-chosen colours depends on its saturation too, not
# just its lightness), and a different rung is a different final lightness
# after the post-gamut clamp — confirmed directly: collapsing this to a
# single flat value changes Blackgold's and the vivid-blue fixture's actual
# pinned end-to-end output. So this remains a real input to candidate
# *selection*, even though its own output value is usually overwritten.
_SATURATION_DELTAS = (0.0, -0.08, 0.08, -0.16, 0.16, -0.24)

# Last-resort hue nudges, in degrees — "tens of degrees at most, staying in
# the same visual family", never a large rotation that could land on a hue
# a person would name differently (e.g. a khaki accent must never nudge all
# the way to green or purple). Only reached when every combination of
# lightness rung and saturation delta at the seed's own hue still can't
# clear MIN_DISTANCE from what's already chosen — empirically under 1% of
# realistic single-anchor cases (see test/test_palette.py).
_HUE_NUDGE_DEGREES = (0, 18, -18, 32, -32, 45, -45, 60, -60)

# -- dominant-seed synthesis: foreground/background carry the theme, ------
# -- accent is a highlight -------------------------------------------------
#
# A sparse theme's `accent` (reinforced by `keyboard.rgb`, which is usually
# the same colour) used to be seeded first, and pass 1 exhausted its entire
# tonal ladder before any other anchor got a look-in — so a theme like
# Sunkissed ("mostly brown and light yellow") produced a palette that was
# five-sixths teal, its accent, rather than reading as itself. `background`
# was also excluded entirely, even though it frequently carries a theme's
# actual dominant hue — just at a lightness too dark for an LED.
#
# The fix treats `foreground` and a lightness-lifted `background` as the
# theme's dominant character (balanced against each other via
# `_weighted_round_robin_variants`, weighted by `_hue_trust` — see below),
# and `accent`/`base` as a one-slot highlight (see `_synthesize_dominant`).
# This only activates when at least one of foreground/background is present
# — see `_dominant_seeds`. When neither is defined at all, this falls back
# to the untouched pre-existing accent-led synthesis below.
#
# Two defects lived in an earlier version of this mechanism, both closed by
# routing every "how much of the fill does this anchor get" decision
# through the single continuous `_hue_trust` ramp below, rather than a
# per-case hand-rolled formula or a hard yes/no gate:
#
# 1. The background/foreground round-robin split was fed a weight that
#    ramped 0..1, but "1" was documented (wrongly) as "an even split" when
#    `_weighted_round_robin_variants`'s actual contract is "this fraction
#    goes entirely to the secondary seed". Any theme with a background
#    saturation >=0.40 — ordinary — got a fill drawn *entirely* from
#    background, zero from foreground: the exact "piling derivations onto
#    one seed" anti-pattern this module exists to eliminate, just relocated
#    from accent to background. Sunkissed's own background (S~0.41) hit
#    this; it only looked balanced because its foreground/background hues
#    are a mere 7 degrees apart. Fixed by making the two-seed split
#    *proportional* to each seed's own trust (`bg_trust / (fg_trust +
#    bg_trust)`) rather than handing the ramp's ceiling straight to
#    "background" — at full trust on both sides that ceiling is a true 0.5,
#    an even split.
# 2. `foreground` participation was a hard boolean gate at
#    DOMINANT_SATURATION_THRESHOLD: a theme with only `accent` + a
#    borderline-saturation `foreground` (no usable background) flipped
#    between two *structurally different* algorithms — the accent-led
#    fallback below the gate, foreground-led synthesis above it — with no
#    ramp between them. Measured: a ~0.01 saturation change (a handful of
#    8-bit units) inverted which hue family held the majority (5 accent : 1
#    foreground became 1 : 5). Fixed by dropping the hard gate for
#    foreground *participation* (it's now always a candidate seed whenever
#    present and lit — see `_dominant_seeds`) and letting `_hue_trust` alone
#    determine its influence over the fill, exactly like background's
#    blend with accent below the gate already did in the single-seed case.
#    `background`'s *participation* gate is intentionally kept hard (see
#    `_dominant_seeds`) — that one is non-negotiable (a near-black
#    background must never contribute a hue at all, not even a
#    barely-weighted one); only its *share once included* needed to stop
#    being all-or-nothing.

# Saturation below which an anchor's hue carries no trust at all as a
# synthesis source (`_hue_trust` returns exactly 0). Reuses MIN_SATURATION
# rather than inventing a second magic number: it's already this module's
# calibrated boundary for "genuinely has a hue" vs "close enough to grey/
# white that hue is noise, not signal". This is the *trust* floor, not a
# participation gate for foreground — see `_hue_trust` and `_dominant_seeds`
# for how each anchor actually uses it. `background`'s participation gate
# is the one place this remains hard: below this threshold, background is
# not merely low-trust, it's excluded from the palette entirely.
DOMINANT_SATURATION_THRESHOLD = MIN_SATURATION

# The lightness a too-dark background is lifted to before use as a seed —
# hue and saturation are preserved exactly (see `_lift_background`); only
# lightness moves, and only upward, never past MAX_LIGHTNESS since it's
# already comfortably inside [MIN_LIGHTNESS, MAX_LIGHTNESS]. 0.4 sits in the
# middle third of that range: high enough to clear MIN_LIGHTNESS (0.18)
# with real margin so it reads unambiguously as "lit", low enough to leave
# room for the tonal ladder to spread both lighter and darker variants
# around it rather than clipping against MAX_LIGHTNESS.
BACKGROUND_LIFT_LIGHTNESS = 0.4

# Saturation at which an anchor's `_hue_trust` reaches 1 (full trust) —
# below DOMINANT_SATURATION_THRESHOLD trust is 0, between the two it ramps
# linearly, at or above this it's flat at 1. Applies identically to
# foreground and background (see `_hue_trust`), so crossing
# DOMINANT_SATURATION_THRESHOLD from either side never flips an anchor's
# contribution from "gets nothing" to "gets everything" in a single step —
# the "no cliff at the threshold" property this module has consistently
# required elsewhere (see SATURATION_RAMP_END). The 0.05 span above the
# gate is deliberately narrow: Sunkissed's own background (S~0.41) and
# foreground (S~0.66) are both already well past it and reach full trust,
# while an anchor only barely above the gate (S~0.36) still carries most of
# its influence from whatever it's blended against, not an instant
# full-strength takeover.
HUE_TRUST_FULL_SATURATION = DOMINANT_SATURATION_THRESHOLD + 0.05

# A highlight is capped at this many slots regardless of how many the
# requested `count` leaves spare after the dominant seeds — "roughly one
# slot out of six, two at most". In practice a single verbatim highlight
# slot is all that's ever needed for count=6 (the only count this codebase
# actually requests); the second slot is a safety valve for pathological
# shortfalls, not the common case.
ACCENT_HIGHLIGHT_MAX_SLOTS = 2


def distance(a: Color, b: Color) -> float:
    """Redmean distance between two RGB colours (0 = identical, ~765 = black/white)."""
    r1, g1, b1 = a
    r2, g2, b2 = b
    rmean = (r1 + r2) / 2
    dr, dg, db = r1 - r2, g1 - g2, b1 - b2
    return math.sqrt(
        (2 + rmean / 256) * dr * dr + 4 * dg * dg + (2 + (255 - rmean) / 256) * db * db
    )


def _is_distinct(candidate: Color, existing: list[Color]) -> bool:
    return all(distance(candidate, c) >= MIN_DISTANCE for c in existing)


def _hls(color: Color) -> tuple[float, float, float]:
    r, g, b = (c / 255 for c in color)
    return colorsys.rgb_to_hls(r, g, b)


def _lightness(color: Color) -> float:
    return _hls(color)[1]


def _saturation(color: Color) -> float:
    return _hls(color)[2]


def _hue_degrees(color: Color) -> float:
    return _hls(color)[0] * 360


def _is_lit(color: Color) -> bool:
    return _lightness(color) >= MIN_LIGHTNESS


def lightness_ladder_by_proximity(seed_lightness: float, rungs: Sequence[float]) -> list[float]:
    """`rungs`, ordered nearest-to-`seed_lightness` first.

    The shared "walk a fixed lightness ladder nearest-to-seed first"
    strategy: try the smallest step away from the seed's own lightness
    first, walking further out only as more distinct candidates are
    needed — "recognisably the theme, with visible variation" rather than
    jumping straight to the extremes. Used both for this module's own
    [MIN_LIGHTNESS, MAX_LIGHTNESS] tonal ladder (`_rungs_by_proximity`
    below) and for `render._lightness_candidates_by_proximity`'s
    post-gamut respacing ladder over the LED-reachable band — same
    strategy, two different ladders, so the walk itself lives in one
    place.
    """
    return sorted(rungs, key=lambda l: abs(l - seed_lightness))


def _rungs_by_proximity(seed_lightness: float) -> list[float]:
    """Lightness rungs (not indices) ordered nearest-to-seed first — see
    `lightness_ladder_by_proximity`."""
    return lightness_ladder_by_proximity(seed_lightness, _LIGHTNESS_RUNGS)


def _saturation_floor(seed_saturation: float) -> float:
    """The minimum output saturation for a variant derived from this seed.

    Genuinely linear in `seed_saturation` up to SATURATION_RAMP_END
    (floor = (seed_saturation / SATURATION_RAMP_END) * MIN_SATURATION), then
    flat at MIN_SATURATION beyond. floor(0) == 0 (a grey seed's variants
    stay grey); floor(SATURATION_RAMP_END) == MIN_SATURATION exactly,
    matching the old flat-floor formula for any meaningfully chromatic
    seed. The single slope-change at SATURATION_RAMP_END is a kink, not a
    jump — the value itself is continuous (and monotonic) everywhere; only
    its derivative changes there.
    """
    ramp = min(seed_saturation / SATURATION_RAMP_END, 1.0)
    return ramp * MIN_SATURATION


def _variant(seed: Color, lightness: float, sat_step: int, hue_nudge_degrees: float = 0.0) -> Color:
    """A variant of `seed` at a fixed `lightness`, with an optional hue nudge.

    Saturation is offset by a step from `_SATURATION_DELTAS` and floored by
    `_saturation_floor` — both scaled by the same ramp, so a seed at S=0
    gets a delta of exactly 0 and a floor of exactly 0 (an exact grey seed
    stays an exact grey regardless of which sat_step/hue_nudge_degrees is
    requested), while a seed at or above SATURATION_RAMP_END reproduces the
    original flat-MIN_SATURATION-floor behaviour exactly.
    """
    h, _, s = _hls(seed)
    ramp = min(s / SATURATION_RAMP_END, 1.0)
    delta = ramp * _SATURATION_DELTAS[sat_step % len(_SATURATION_DELTAS)]
    new_s = min(max(s + delta, _saturation_floor(s)), 1.0)
    new_h = (h + hue_nudge_degrees / 360) % 1.0
    r2, g2, b2 = colorsys.hls_to_rgb(new_h, lightness, new_s)
    return (round(r2 * 255), round(g2 * 255), round(b2 * 255))


def _tonal_variant(seed: Color, lightness: float, sat_step: int) -> Color:
    """A same-hue variant of `seed` on a fixed lightness rung.

    For a seed at exactly S=0, this reduces to an exact grey regardless of
    `sat_step`: `_variant`'s ramp is 0, so its delta and floor are both
    exactly 0. Hue is mathematically undefined at zero saturation
    (`colorsys` just happens to return 0.0 for it) but is harmless here
    since the resulting saturation is exactly 0 too, and
    `colorsys.hls_to_rgb` ignores hue entirely at S=0.
    """
    return _variant(seed, lightness, sat_step)


def _hue_nudged_variant(seed: Color, lightness: float, sat_step: int, nudge_index: int) -> Color:
    """Last-resort: a `_tonal_variant` with a small additional hue nudge."""
    nudge = _HUE_NUDGE_DEGREES[nudge_index % len(_HUE_NUDGE_DEGREES)]
    return _variant(seed, lightness, sat_step, hue_nudge_degrees=nudge)


def _named_colors(colors: dict) -> list[Color]:
    found = []
    for name in PALETTE_NAMES:
        value = colors.get(name)
        if value is None:
            continue
        try:
            found.append(theme.parse_hex(value, name))
        except ValueError:
            continue
    return found


def _foreground_anchor(colors: dict) -> Color | None:
    value = colors.get("foreground")
    if value is None:
        return None
    try:
        return theme.parse_hex(value, "foreground")
    except ValueError:
        return None


def _background_anchor(colors: dict) -> Color | None:
    value = colors.get("background")
    if value is None:
        return None
    try:
        return theme.parse_hex(value, "background")
    except ValueError:
        return None


def _lift_background(bg: Color) -> Color:
    """`bg` with its hue and saturation preserved but lightness raised.

    Only raises — a background already at or above BACKGROUND_LIFT_LIGHTNESS
    is returned unchanged, since the whole point is rescuing a too-dark
    background, not imposing a fixed lightness on every one.
    """
    h, l, s = _hls(bg)
    if l >= BACKGROUND_LIFT_LIGHTNESS:
        return bg
    r, g, b = colorsys.hls_to_rgb(h, BACKGROUND_LIFT_LIGHTNESS, s)
    return (round(r * 255), round(g * 255), round(b * 255))


def _dominant_seeds(colors: dict) -> tuple[Color | None, Color | None]:
    """(foreground, lifted background) candidates for the palette's dominant
    character — either may be None.

    `foreground` participates whenever it's present and lit, *regardless of
    its own saturation*: trust in its hue is a continuous question handled
    downstream by `_hue_trust` (see `_synthesize_dominant`), not a
    participation gate here. Excluding it outright below some saturation
    would flip which of two structurally different algorithms runs right at
    that boundary — exactly the cliff `_hue_trust` exists to avoid (see the
    module-level comment above DOMINANT_SATURATION_THRESHOLD).

    `background` is different: it keeps a hard participation gate at
    DOMINANT_SATURATION_THRESHOLD, non-negotiable, because a near-black
    background (e.g. Blackgold's `#0D0D0D`) must never contribute a hue at
    all — hue is mathematically undefined at zero saturation, so even a
    barely-weighted contribution would inject grey. When it does qualify,
    it's lifted into a visible lightness band (see `_lift_background`)
    before its saturation is (re-)checked and before it's returned, so a
    caller never sees it at its own too-dark raw lightness.
    """
    foreground = _foreground_anchor(colors)
    fg_seed = foreground if foreground is not None and _is_lit(foreground) else None

    background = _background_anchor(colors)
    bg_seed = None
    if background is not None and _saturation(background) >= DOMINANT_SATURATION_THRESHOLD:
        bg_seed = _lift_background(background)

    return fg_seed, bg_seed


def _hue_trust(saturation: float) -> float:
    """How much an anchor's hue should be trusted as a dominant synthesis
    source, continuous in `saturation`: 0 at or below
    DOMINANT_SATURATION_THRESHOLD, ramping linearly up to 1 by
    HUE_TRUST_FULL_SATURATION, flat at 1 beyond.

    This is the single mechanism behind every "how much of the fill slots
    does this anchor get" decision in `_synthesize_dominant` — background
    alone vs. accent, foreground alone vs. accent, and foreground vs.
    background when both qualify — so an anchor's influence always ramps in
    rather than switching on all at once at a boundary.
    """
    span = HUE_TRUST_FULL_SATURATION - DOMINANT_SATURATION_THRESHOLD
    ramp = (saturation - DOMINANT_SATURATION_THRESHOLD) / span
    return min(max(ramp, 0.0), 1.0)


def _weighted_round_robin_variants(primary_seed: Color, secondary_seed: Color, secondary_weight: float):
    """Tonal variants of `primary_seed` and `secondary_seed`, interleaved so
    the long-run fraction drawn from `secondary_seed` approaches
    `secondary_weight` — a Bresenham-style accumulator rather than strict
    alternation, so a low weight still spreads its rare secondary picks out
    instead of clumping them at the end. Each seed's own ladder is walked
    nearest-lightness-first, same as everywhere else in this module.
    """
    primary_rungs = _rungs_by_proximity(_lightness(primary_seed))
    secondary_rungs = _rungs_by_proximity(_lightness(secondary_seed))
    primary_step = secondary_step = 0
    accumulator = 0.0
    while primary_step < _RUNG_COUNT or secondary_step < _RUNG_COUNT:
        accumulator += secondary_weight
        take_secondary = secondary_step < _RUNG_COUNT and (
            accumulator >= 1.0 or primary_step >= _RUNG_COUNT
        )
        if take_secondary:
            accumulator = max(accumulator - 1.0, 0.0)
            yield _tonal_variant(secondary_seed, secondary_rungs[secondary_step], secondary_step)
            secondary_step += 1
        else:
            yield _tonal_variant(primary_seed, primary_rungs[primary_step], primary_step)
            primary_step += 1


def _synthesize_dominant(
    colors: dict, count: int, base: Color, result: list[Color], fg_seed: Color | None, bg_seed: Color | None
) -> list[Color]:
    """The dominant-seed path: `fg_seed`/`bg_seed` carry the palette,
    `base` (accent) is a highlight capped at ACCENT_HIGHLIGHT_MAX_SLOTS. At
    least one of `fg_seed`/`bg_seed` is not None — callers only reach this
    via `_dominant_seeds` finding one.

    Every fill-slot split below is weighted by `_hue_trust`, not a hard
    on/off decision:

    - Two seeds (`fg_seed` and `bg_seed` both present): the fill is split
      between them in proportion to each one's own trust
      (`bg_trust / (fg_trust + bg_trust)`) — at full trust on both sides
      that's a true 0.5, an even split, not "background takes the ladder
      outright" (see the module comment above DOMINANT_SATURATION_THRESHOLD
      for the bug this replaced).
    - One seed only: the fill is blended between that seed and `base`
      (accent), weighted by the seed's own trust — accent fills in for
      however much of the seed's own hue isn't yet trusted. This is why a
      background-only theme's fill doesn't jump straight from "all accent"
      to "all background" the instant background clears
      DOMINANT_SATURATION_THRESHOLD, and — since `fg_seed` is no longer
      gated by its own saturation (see `_dominant_seeds`) — why a
      foreground-only theme gets the identical smoothing across its own
      threshold crossing, closing what used to be a second, un-smoothed
      cliff. Accent stepping in here isn't counted against
      ACCENT_HIGHLIGHT_MAX_SLOTS — it's a continuation of "accent carries it
      when nothing else is trusted yet", not a highlight overflow.
    """

    def try_add(candidate: Color | None) -> bool:
        if candidate is not None and _is_lit(candidate) and _is_distinct(candidate, result):
            result.append(candidate)
            return True
        return False

    try_add(fg_seed)
    try_add(bg_seed)

    accent_slots_used = 1 if try_add(base) else 0

    if len(result) < count:
        if fg_seed is not None and bg_seed is not None:
            fg_trust = _hue_trust(_saturation(fg_seed))
            bg_trust = _hue_trust(_saturation(_background_anchor(colors)))
            total_trust = fg_trust + bg_trust
            bg_share = bg_trust / total_trust if total_trust > 0 else 0.5
            for candidate in _weighted_round_robin_variants(fg_seed, bg_seed, bg_share):
                if len(result) >= count:
                    break
                try_add(candidate)
        elif bg_seed is not None:
            bg_trust = _hue_trust(_saturation(_background_anchor(colors)))
            for candidate in _weighted_round_robin_variants(base, bg_seed, bg_trust):
                if len(result) >= count:
                    break
                try_add(candidate)
        else:
            fg_trust = _hue_trust(_saturation(fg_seed))
            for candidate in _weighted_round_robin_variants(base, fg_seed, fg_trust):
                if len(result) >= count:
                    break
                try_add(candidate)

    # Safety valve: a second highlight slot, only reached if the dominant
    # seeds' full ladders still couldn't fill `count` (not the common case
    # at count=6, where 16 rungs per seed is ample).
    if len(result) < count and accent_slots_used < ACCENT_HIGHLIGHT_MAX_SLOTS:
        for sat_step, lightness in enumerate(_rungs_by_proximity(_lightness(base))):
            if len(result) >= count or accent_slots_used >= ACCENT_HIGHLIGHT_MAX_SLOTS:
                break
            if try_add(_tonal_variant(base, lightness, sat_step)):
                accent_slots_used += 1

    # Last resort: small hue nudges across whatever dominant seeds exist,
    # mirroring pass 2 of the fallback synthesis below.
    if len(result) < count:
        seeds = [s for s in (fg_seed, bg_seed) if s is not None] or [base]
        for nudge_index in range(len(_HUE_NUDGE_DEGREES)):
            for seed in seeds:
                for sat_step, lightness in enumerate(_rungs_by_proximity(_lightness(seed))):
                    if len(result) >= count:
                        break
                    try_add(_hue_nudged_variant(seed, lightness, sat_step, nudge_index))
                if len(result) >= count:
                    break
            if len(result) >= count:
                break

    return result[:count]


def _anchors(colors: dict, base: Color) -> list[Color]:
    found = [base]
    for name in ANCHOR_NAMES:
        value = colors.get(name)
        if value is None:
            continue
        try:
            found.append(theme.parse_hex(value, name))
        except ValueError:
            continue
    return found


def synthesize(colors: dict, count: int, base: Color) -> list[Color]:
    """Produce `count` visually distinct, visibly-lit colours for a theme.

    Prefers the theme's own named palette (`red`..`magenta`, PALETTE_NAMES
    order) verbatim — a theme that defines all of them is returned
    unchanged *by this function*, so this is a strict no-regression for
    every stock Omarchy theme's colour *selection*. Where names are
    missing, colours are drawn from other theme anchors (`accent`,
    `foreground`, ...) verbatim, kept as-is even when two anchors differ in
    hue (they're the theme's own colours). Any remaining shortfall is
    synthesised tonally: same-hue variants of the anchors already found,
    walking lightness and saturation continuously (see `_saturation_floor`)
    — a barely-chromatic seed gets barely-chromatic variants, not a hue
    conjured from a saturation it never had. Only if that can't find enough
    separation does hue get nudged, in small last-resort steps.

    "Unchanged" above describes this function only, deliberately, and does
    not extend to what ultimately reaches the hardware: a later, separate
    stage (`render._led_gamut_adjust`, applied once at the true point of
    emission) may still lift a verbatim theme colour's saturation, because
    a pale colour reads as washed-out on an LED regardless of whether it
    came from the theme verbatim or from synthesis here. That stage
    preserves hue, not bytes — see test_render.py's
    `test_palette_mode_preserves_hue_of_a_full_named_theme_even_though_bytes_change`
    for the contract that actually reaches the keyboard.
    """
    named = _named_colors(colors)
    if len(named) >= count:
        return named[:count]

    result = list(named)

    fg_seed, bg_seed = _dominant_seeds(colors)
    if fg_seed is not None or bg_seed is not None:
        return _synthesize_dominant(colors, count, base, result, fg_seed, bg_seed)

    for candidate in _anchors(colors, base):
        if len(result) >= count:
            break
        if _is_lit(candidate) and _is_distinct(candidate, result):
            result.append(candidate)

    if len(result) >= count:
        return result[:count]

    # A copy, not an alias: `result` is about to be mutated by pass 1/2
    # below, and `seeds` must stay pinned to the theme's own anchors (found
    # so far) rather than silently growing to include pass 1's own
    # synthesised output as further "seeds" for pass 2.
    seeds = list(result) if result else [base]

    # Pass 1: pure tonal variants — hue fixed to each seed's own hue, and
    # saturation continuous with the seed's own (see `_variant`). Every
    # seed, regardless of saturation, draws from the same single lightness
    # ladder — see _RUNG_COUNT above for why that matters.
    for seed in seeds:
        seed_l = _lightness(seed)
        for sat_step, lightness in enumerate(_rungs_by_proximity(seed_l)):
            if len(result) >= count:
                break
            candidate = _tonal_variant(seed, lightness, sat_step)
            if _is_lit(candidate) and _is_distinct(candidate, result):
                result.append(candidate)
        if len(result) >= count:
            break

    # Pass 2 (last resort): the same lightness/saturation ladder with a
    # small hue nudge layered on, only reached when pass 1 fell short.
    if len(result) < count:
        for nudge_index in range(len(_HUE_NUDGE_DEGREES)):
            for seed in seeds:
                seed_l = _lightness(seed)
                for sat_step, lightness in enumerate(_rungs_by_proximity(seed_l)):
                    if len(result) >= count:
                        break
                    candidate = _hue_nudged_variant(seed, lightness, sat_step, nudge_index)
                    if _is_lit(candidate) and _is_distinct(candidate, result):
                        result.append(candidate)
                if len(result) >= count:
                    break
            if len(result) >= count:
                break

    return result[:count]
