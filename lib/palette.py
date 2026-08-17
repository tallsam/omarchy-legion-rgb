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
band first, preserving its hue and saturation (see `_lift_background`) —
and only used at all when that hue is trustworthy, i.e. meaningfully
saturated (see DOMINANT_SATURATION_THRESHOLD), so a near-black background
like Blackgold's never injects grey. When neither foreground nor background
qualifies, synthesis falls back to the original accent-led behaviour below.
"""

import colorsys
import math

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

# Saturation offsets layered onto each lightness rung, small enough that
# "distinct band" still reads as "same colour, different shade" rather than
# a different colour entirely.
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
# `_weighted_round_robin_variants`), and `accent`/`base` as a one-slot
# highlight (see `_synthesize_dominant`). This only activates when at least
# one of foreground/background has a hue worth trusting — see
# `_dominant_seeds` and DOMINANT_SATURATION_THRESHOLD. When neither
# qualifies (no foreground or background defined, or both too close to
# achromatic to have a meaningful hue — e.g. Blackgold's near-black
# `#0D0D0D` background with no foreground at all would also fall here),
# this falls back to the untouched pre-existing accent-led synthesis below.

# Saturation below which an anchor's *hue* is not trusted as a synthesis
# source at all, whether that anchor is `foreground` or `background`.
# Reuses MIN_SATURATION rather than inventing a second magic number: it's
# already this module's calibrated boundary for "genuinely has a hue" vs
# "close enough to grey/white that hue is noise, not signal" — see e.g. the
# vivid-blue fixture's near-white foreground (S~0.20), which every existing
# test already treats as noise via this same MIN_SATURATION check. Reusing
# it here means that exact fixture's `foreground` still fails the dominant-
# seed gate (0.20 < 0.35) and that theme's synthesis is untouched by this
# change, while Sunkissed's background (S~0.41) and foreground (S~0.66),
# and Blackgold's foreground (S~0.59), all clear it comfortably.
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

# Once background clears DOMINANT_SATURATION_THRESHOLD, its *share* of the
# foreground/background round-robin ramps from ~0 (right at the gate) up to
# a full 1:1 split by this saturation, rather than jumping straight to a
# full share the instant it clears the gate — the "no cliff at the
# threshold" property this module has consistently required elsewhere
# (see SATURATION_RAMP_END). The 0.05 span above the gate is deliberately
# narrow: Sunkissed's own background (S~0.41) is already well past it and
# reaches a full, balanced split, while a background only barely above the
# gate (S~0.36) still reads as mostly foreground with background just
# starting to show through, not an instant 50/50 split.
DOMINANT_BALANCE_FULL_SATURATION = DOMINANT_SATURATION_THRESHOLD + 0.05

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


def _rungs_by_proximity(seed_lightness: float) -> list[int]:
    """Rung indices ordered nearest-to-seed first.

    So the first tonal variants tried are the smallest step away from the
    seed's own lightness, walking further out only as more are needed —
    "recognisably the theme, with visible variation" rather than jumping
    straight to the extremes.
    """
    return sorted(
        range(_RUNG_COUNT), key=lambda i: abs(_LIGHTNESS_RUNGS[i] - seed_lightness)
    )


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


def _tonal_variant(seed: Color, rung_index: int, sat_step: int) -> Color:
    """A same-hue variant of `seed` on a fixed lightness rung.

    For a seed at exactly S=0, this reduces to an exact grey regardless of
    `sat_step`: `_variant`'s ramp is 0, so its delta and floor are both
    exactly 0. Hue is mathematically undefined at zero saturation
    (`colorsys` just happens to return 0.0 for it) but is harmless here
    since the resulting saturation is exactly 0 too, and
    `colorsys.hls_to_rgb` ignores hue entirely at S=0.
    """
    return _variant(seed, _LIGHTNESS_RUNGS[rung_index], sat_step)


def _hue_nudged_variant(seed: Color, rung_index: int, sat_step: int, nudge_index: int) -> Color:
    """Last-resort: a `_tonal_variant` with a small additional hue nudge."""
    nudge = _HUE_NUDGE_DEGREES[nudge_index % len(_HUE_NUDGE_DEGREES)]
    return _variant(seed, _LIGHTNESS_RUNGS[rung_index], sat_step, hue_nudge_degrees=nudge)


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
    """(foreground, lifted background) seeds trustworthy as the palette's
    dominant hue source — either may be None if that anchor is missing,
    unparseable, unlit, or too close to achromatic to have a meaningful hue
    (see DOMINANT_SATURATION_THRESHOLD). `background` is lifted into a
    visible lightness band (see `_lift_background`) before its saturation is
    checked and before it's returned, so a caller never sees it at its own
    too-dark raw lightness.
    """
    foreground = _foreground_anchor(colors)
    fg_seed = (
        foreground
        if foreground is not None
        and _is_lit(foreground)
        and _saturation(foreground) >= DOMINANT_SATURATION_THRESHOLD
        else None
    )

    background = _background_anchor(colors)
    bg_seed = None
    if background is not None and _saturation(background) >= DOMINANT_SATURATION_THRESHOLD:
        bg_seed = _lift_background(background)

    return fg_seed, bg_seed


def _background_balance_weight(background_saturation: float) -> float:
    """The lifted background's share of the foreground/background
    round-robin, ramping from 0 at DOMINANT_SATURATION_THRESHOLD (the gate
    it just cleared) to 1 (an even split) by DOMINANT_BALANCE_FULL_SATURATION.
    """
    span = DOMINANT_BALANCE_FULL_SATURATION - DOMINANT_SATURATION_THRESHOLD
    ramp = (background_saturation - DOMINANT_SATURATION_THRESHOLD) / span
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

    When background is the *only* dominant seed (no usable foreground), its
    share of the remaining slots is blended with `base` (accent) via
    `_background_balance_weight` rather than handed the ladder outright —
    background only just cleared DOMINANT_SATURATION_THRESHOLD in that
    zone, and accent stepping in to fill the rest is a continuation of the
    same "accent carries it when nothing else qualifies" behaviour used
    when background doesn't clear the gate at all, not a highlight overflow
    — so it isn't counted against ACCENT_HIGHLIGHT_MAX_SLOTS. This keeps the
    DOMINANT_SATURATION_THRESHOLD crossing smooth for a background-only
    theme (see test_no_abrupt_jump_in_background_family_presence_around_the_gate):
    without it, a background at saturation 0.351 would instantly hand over
    ~5 of 6 slots that a background at 0.349 handed to accent entirely.
    When foreground is also present, foreground already fills that role on
    the low side of the ramp (see the two-seed branch below), so no such
    blend is needed there.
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
            background = _background_anchor(colors)
            bg_weight = _background_balance_weight(_saturation(background))
            for candidate in _weighted_round_robin_variants(fg_seed, bg_seed, bg_weight):
                if len(result) >= count:
                    break
                try_add(candidate)
        elif bg_seed is not None:
            background = _background_anchor(colors)
            bg_weight = _background_balance_weight(_saturation(background))
            for candidate in _weighted_round_robin_variants(base, bg_seed, bg_weight):
                if len(result) >= count:
                    break
                try_add(candidate)
        else:
            for sat_step, rung_index in enumerate(_rungs_by_proximity(_lightness(fg_seed))):
                if len(result) >= count:
                    break
                try_add(_tonal_variant(fg_seed, rung_index, sat_step))

    # Safety valve: a second highlight slot, only reached if the dominant
    # seeds' full ladders still couldn't fill `count` (not the common case
    # at count=6, where 16 rungs per seed is ample).
    if len(result) < count and accent_slots_used < ACCENT_HIGHLIGHT_MAX_SLOTS:
        for sat_step, rung_index in enumerate(_rungs_by_proximity(_lightness(base))):
            if len(result) >= count or accent_slots_used >= ACCENT_HIGHLIGHT_MAX_SLOTS:
                break
            if try_add(_tonal_variant(base, rung_index, sat_step)):
                accent_slots_used += 1

    # Last resort: small hue nudges across whatever dominant seeds exist,
    # mirroring pass 2 of the fallback synthesis below.
    if len(result) < count:
        seeds = [s for s in (fg_seed, bg_seed) if s is not None] or [base]
        for nudge_index in range(len(_HUE_NUDGE_DEGREES)):
            for seed in seeds:
                for sat_step, rung_index in enumerate(_rungs_by_proximity(_lightness(seed))):
                    if len(result) >= count:
                        break
                    try_add(_hue_nudged_variant(seed, rung_index, sat_step, nudge_index))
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
    unchanged, so this is a strict no-regression for every stock Omarchy
    theme. Where names are missing, colours are drawn from other theme
    anchors (`accent`, `foreground`, ...) verbatim, kept as-is even when two
    anchors differ in hue (they're the theme's own colours). Any remaining
    shortfall is synthesised tonally: same-hue variants of the anchors
    already found, walking lightness and saturation continuously (see
    `_saturation_floor`) — a barely-chromatic seed gets barely-chromatic
    variants, not a hue conjured from a saturation it never had. Only if
    that can't find enough separation does hue get nudged, in small
    last-resort steps.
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
        for sat_step, rung_index in enumerate(_rungs_by_proximity(seed_l)):
            if len(result) >= count:
                break
            candidate = _tonal_variant(seed, rung_index, sat_step)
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
                for sat_step, rung_index in enumerate(_rungs_by_proximity(seed_l)):
                    if len(result) >= count:
                        break
                    candidate = _hue_nudged_variant(seed, rung_index, sat_step, nudge_index)
                    if _is_lit(candidate) and _is_distinct(candidate, result):
                        result.append(candidate)
                if len(result) >= count:
                    break
            if len(result) >= count:
                break

    return result[:count]
