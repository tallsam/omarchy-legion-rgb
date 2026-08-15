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
"""

import colorsys
import math

from . import theme

Color = tuple[int, int, int]

# Theme's named colours, in a fixed rainbow-ish order so a multi-colour
# effect reads as deliberate rather than shuffled.
PALETTE_NAMES = ("red", "yellow", "green", "cyan", "blue", "magenta")

# Other theme anchors to draw distinct colours from, after the named
# palette, in preference order. `background` is deliberately excluded: it is
# often near-black, and a near-black LED reads as "off", not "part of the
# palette" — that would look like dead zones on the keyboard.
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

# Saturation floor below which a colour reads as greyscale rather than a hue
# — theme-provided anchors are trusted as-is and never checked against this,
# but every synthesised variant's saturation is pulled toward at least this,
# via a *continuous ramp* (SATURATION_RAMP_END below), not applied flat.
MIN_SATURATION = 0.35

# A variant's saturation floor ramps linearly from the seed's own saturation
# (at seed S=0, floor=0 — see `_saturation_floor`) up to MIN_SATURATION (at
# seed S>=SATURATION_RAMP_END). A *flat* MIN_SATURATION floor — applied the
# same regardless of how saturated the seed actually was — is what used to
# make a seed's own saturation irrelevant below the floor: two real 8-bit
# colours one RGB unit apart, e.g. (118,118,130) S=0.0484 and (118,118,131)
# S=0.0522, straddling the old hard achromatic/chromatic threshold (0.05),
# synthesised a pure grey ladder and a fully-saturated blue ladder
# respectively — a discontinuity in output for an imperceptible change in
# input. The ramp fixes that: a nearly-grey seed's variants stay nearly
# grey, and only a *meaningfully* chromatic seed gets the full floor.
#
# 0.10 was chosen, not the 0.2-0.3 an unconstrained choice might land on,
# because it must stay at or below Blackgold's accent saturation (~0.111):
# once a seed's saturation reaches SATURATION_RAMP_END, this floor reduces
# to exactly MIN_SATURATION regardless of how far above it sits, so this is
# the largest value that still leaves Blackgold's (and vivid-blue's, whose
# anchors sit far higher still) output mathematically identical to before
# this ramp existed — required, since both are pinned byte-for-byte by
# regression tests.
SATURATION_RAMP_END = 0.10

# Absolute lightness rungs a tonal variant is placed on, evenly spaced
# across [MIN_LIGHTNESS, MAX_LIGHTNESS]. These are *absolute* targets, not
# deltas from the seed's own lightness: a delta-based walk (seed lightness
# +/- a step, clamped into range) collapses multiple steps onto the same
# clamped value whenever the seed sits near either end of the range — e.g.
# several "darker" steps from an already-dark seed all clamp to
# MIN_LIGHTNESS and become the same colour. Fixed rungs can't collide that
# way regardless of the seed.
_RUNG_COUNT = 6
_LIGHTNESS_RUNGS = tuple(
    MIN_LIGHTNESS + (MAX_LIGHTNESS - MIN_LIGHTNESS) * i / (_RUNG_COUNT - 1)
    for i in range(_RUNG_COUNT)
)

# A separate, finer lightness ladder used for any seed inside the ramp zone
# (saturation < SATURATION_RAMP_END) — a numerical-collision safeguard, not
# a colour one. Below that saturation, `_variant`'s continuous ramp keeps
# chroma low, so redmean distance between candidates comes mostly from
# lightness alone — much like a seed with literally zero saturation. With
# only 6 ordinary rungs, an unlucky seed lightness sitting almost exactly
# between two of them can lose *both* neighbours to the distinctness check
# (each too close to the seed), and 12 rungs still measurably fails
# (fuzz-tested: dozens of failures per 300 trials in the low-saturation
# zone). 16 rungs was the smallest count that eliminated failures across
# 15,000 fuzz trials spanning the full ramp zone (S in [0, 0.10)) — see
# test/test_palette.py. A seed at or above SATURATION_RAMP_END uses the
# ordinary 6-rung ladder — required for Blackgold/vivid-blue, both pinned
# byte-for-byte, to reproduce their exact pre-ramp output.
_LOW_SATURATION_RUNG_COUNT = 16
_LOW_SATURATION_LIGHTNESS_RUNGS = tuple(
    MIN_LIGHTNESS + (MAX_LIGHTNESS - MIN_LIGHTNESS) * i / (_LOW_SATURATION_RUNG_COUNT - 1)
    for i in range(_LOW_SATURATION_RUNG_COUNT)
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
    """Rung indices ordered nearest-to-seed first, over the ordinary 6-rung ladder.

    So the first tonal variants tried are the smallest step away from the
    seed's own lightness, walking further out only as more are needed —
    "recognisably the theme, with visible variation" rather than jumping
    straight to the extremes.
    """
    return sorted(
        range(_RUNG_COUNT), key=lambda i: abs(_LIGHTNESS_RUNGS[i] - seed_lightness)
    )


def _low_saturation_rungs_by_proximity(seed_lightness: float) -> list[int]:
    """Like `_rungs_by_proximity`, but over the finer low-saturation ladder."""
    return sorted(
        range(_LOW_SATURATION_RUNG_COUNT),
        key=lambda i: abs(_LOW_SATURATION_LIGHTNESS_RUNGS[i] - seed_lightness),
    )


def _is_low_saturation(saturation: float) -> bool:
    """Whether a seed is inside the ramp zone — see SATURATION_RAMP_END."""
    return saturation < SATURATION_RAMP_END


def _saturation_floor(seed_saturation: float) -> float:
    """The minimum output saturation for a variant derived from this seed.

    Ramps linearly from the seed's own saturation (floor=0 at seed S=0 — a
    grey seed's variants stay grey) up to MIN_SATURATION (at seed
    S>=SATURATION_RAMP_END, where this reduces to exactly MIN_SATURATION
    regardless of `seed_saturation`, matching the old flat-floor formula
    for any meaningfully chromatic seed). Continuous and monotonic in
    `seed_saturation` — no threshold at which a one-unit RGB change in the
    seed causes a step change in the floor.
    """
    ramp = min(seed_saturation / SATURATION_RAMP_END, 1.0)
    return seed_saturation + ramp * (MIN_SATURATION - seed_saturation)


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
    """A same-hue variant of `seed` on a fixed ordinary-ladder lightness rung."""
    return _variant(seed, _LIGHTNESS_RUNGS[rung_index], sat_step)


def _hue_nudged_variant(seed: Color, rung_index: int, sat_step: int, nudge_index: int) -> Color:
    """Last-resort: a `_tonal_variant` with a small additional hue nudge."""
    nudge = _HUE_NUDGE_DEGREES[nudge_index % len(_HUE_NUDGE_DEGREES)]
    return _variant(seed, _LIGHTNESS_RUNGS[rung_index], sat_step, hue_nudge_degrees=nudge)


def _low_saturation_variant(seed: Color, rung_index: int, sat_step: int) -> Color:
    """A variant of a low-saturation `seed` — same ramp maths, finer lightness ladder.

    For a seed at exactly S=0, this reduces to an exact grey regardless of
    `sat_step`: `_variant`'s ramp is 0, so its delta and floor are both
    exactly 0. Hue is mathematically undefined at zero saturation
    (`colorsys` just happens to return 0.0 for it) but is harmless here
    since the resulting saturation is exactly 0 too, and
    `colorsys.hls_to_rgb` ignores hue entirely at S=0.
    """
    return _variant(seed, _LOW_SATURATION_LIGHTNESS_RUNGS[rung_index], sat_step)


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
    # saturation continuous with the seed's own (see `_variant`). A seed
    # inside the ramp zone (saturation < SATURATION_RAMP_END) uses the
    # finer low-saturation lightness ladder instead — a numerical safeguard
    # against losing rungs to the distinctness check when chroma-based
    # separation is weak (see _LOW_SATURATION_LIGHTNESS_RUNGS), not a
    # colour-manufacturing concern: every seed, in or out of the ramp zone,
    # goes through the exact same continuous saturation formula.
    for seed in seeds:
        _, seed_l, seed_s = _hls(seed)
        if _is_low_saturation(seed_s):
            for sat_step, rung_index in enumerate(_low_saturation_rungs_by_proximity(seed_l)):
                if len(result) >= count:
                    break
                candidate = _low_saturation_variant(seed, rung_index, sat_step)
                if _is_lit(candidate) and _is_distinct(candidate, result):
                    result.append(candidate)
        else:
            for sat_step, rung_index in enumerate(_rungs_by_proximity(seed_l)):
                if len(result) >= count:
                    break
                candidate = _tonal_variant(seed, rung_index, sat_step)
                if _is_lit(candidate) and _is_distinct(candidate, result):
                    result.append(candidate)
        if len(result) >= count:
            break

    # Pass 2 (last resort): the same lightness/saturation ladder with a
    # small hue nudge layered on, only reached when pass 1 fell short. Uses
    # the ordinary ladder and `_variant`'s continuous ramp for every seed —
    # for a low-saturation seed this is safe (not a hue-manufacturing
    # regression) because the ramp keeps the saturation delta and floor
    # small there regardless of the hue nudge requested.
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
