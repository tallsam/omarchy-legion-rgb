"""Turns a config plus a theme palette into Spectrum effect blobs."""

import colorsys
from collections.abc import Sequence

from . import layout, palette, spectrum, theme

Color = tuple[int, int, int]

# Theme's named colours, in a fixed rainbow-ish order so a multi-colour
# effect reads as deliberate rather than shuffled. Shared by `palette` mode
# (one colour per key region) and `effect` mode (the full list handed to the
# controller's own animation). Re-exported from lib.palette, which owns the
# synthesis those two modes now use.
PALETTE_NAMES = palette.PALETTE_NAMES


# -- LED gamut floor: hue-preserving saturation lift, applied once at the --
# -- point of emission ------------------------------------------------------
#
# A theme's colours are chosen to read well on a monitor, against a dark UI
# background that gives the eye something to compare them to. A pale,
# low-chroma colour like Blackgold's foreground (#ebdbb2, "cream") reads
# unambiguously warm/gold there. An RGB LED gives the eye nothing to
# compare to: all three channels are driven hard with nothing around them,
# and the weakest channel (blue, for a warm/gold theme) reads as "missing"
# rather than "a little less present" — so the same #ebdbb2 reads as
# washed-out pink-white on hardware instead of gold. This is not a
# synthesis defect (`palette._saturation_floor` already exists precisely to
# respect a pale-but-real theme colour rather than override it) — it's a
# display-gamut mismatch that has to be corrected exactly once, right
# before the bytes leave this process, regardless of whether the colour
# came from the theme verbatim or from `palette.synthesize`. Applying it
# here — the one place every mode's colours pass through on the way to
# `spectrum.build_effect` — means `accent`, `layered`, `palette` and
# `effect` all get it uniformly; none of them talk to the device any other
# way.
#
# The floor is evaluated in HSV terms — saturation = (max-min)/max of the
# 0-255 channel values — not the HLS saturation `lib.palette` otherwise
# uses throughout. The two genuinely disagree here, which is exactly why
# this needed a second, separate mechanism rather than reusing
# `palette.MIN_SATURATION`: HLS saturation is normalised against how much
# "room" is left to pure black or white at a colour's own lightness, so a
# very light colour's small absolute channel spread reads as a *large*
# fraction of that (tiny) remaining room — #ebdbb2 scores 0.59 in HLS,
# "already saturated", which is precisely why the theme-verbatim path never
# touched it. HSV saturation instead asks "how far below the brightest
# channel do the other two fall", which is the quantity that actually
# predicts an LED's channel imbalance — #ebdbb2 scores 0.24 there, correctly
# flagged as needing a lift.
#
# The lift itself follows the exact shape of `palette._saturation_floor`: a
# ramp from 0 up to LED_SATURATION_FLOOR as the colour's own HSV saturation
# climbs from 0 to `palette.SATURATION_RAMP_END`, flat at
# LED_SATURATION_FLOOR beyond — floor(0) == 0 exactly, so a colour with
# genuinely no hue is returned byte-identical. Reusing
# `SATURATION_RAMP_END` rather than inventing a new epsilon is deliberate:
# it is this codebase's one and only "is this colour's hue meaningful, or
# is it close enough to grey that hue is noise" boundary, arrived at after
# three separate bugs (see `lib/palette.py`'s module docstring) each
# manufactured a hue a theme never specified out of a near-achromatic
# colour. Reusing it here, rather than a fourth bespoke threshold, is what
# keeps a greyscale theme (`#808080` and family, channel spread 0) exempt:
# HSV saturation is 0.0 for any such colour, so ramp == 0, floor == 0,
# lifting nothing.
#
# 0.5 was tuned by eye against Blackgold's five palette-mode region
# colours: `home` (S 0.53) and `modifier` (S 0.59) already read as gold on
# the hardware and must be left alone; `function` (S 0.24), `upper`
# (S 0.29) and `lower` (S 0.35) all read as washed-out and must not. 0.5
# sits strictly between the two groups, so it lifts every washed-out entry
# without perturbing the two that already look right.
LED_SATURATION_FLOOR = 0.5

# -- hardware-calibrated LED gamut ----------------------------------------
#
# These are not theoretical. They come from writing test patterns to this
# keyboard and asking the user what they saw:
#
#   #ffaa00  hue 40  L 0.50  S 1.00  -> "gold"                (correct)
#   #d99f2b  hue 40  L 0.51  S 0.70  -> not gold
#   #f3cd91  hue 37  L 0.76  S 0.80  -> "pink"
#   #8f663d  hue 30  L 0.40  S 0.40  -> "pink"
#   #b27700  hue 40  L 0.35  S 1.00  -> "less bright orange"  (correct)
#
# Two rules fall out. Saturation must be near maximum: below roughly 0.8 a
# colour washes out and reads pink whatever its hue. And lightness must stay
# mid-range: above ~0.6 all three channels are driven hard and the result
# reads as white or pink. Lightness *is* a usable variation axis, but only
# at full saturation.
#
# The consequence, stated plainly because it is a real limitation rather
# than a bug: this plugin preserves a theme's hues but not its tone. Muted,
# pastel and brown tones are not renderable here -- brown is a dark
# desaturated orange that only reads as brown against a bright surround,
# which a keyboard does not have.
LED_SATURATION = 0.95
LED_MIN_LIGHTNESS = 0.30
LED_MAX_LIGHTNESS = 0.55

# Below this HLS saturation a colour has no meaningful hue. Forcing
# saturation onto it would manufacture a colour the theme never had -- the
# single most-repeated defect in this codebase's history. Greys stay grey
# and vary by lightness alone.
LED_ACHROMATIC_EPSILON = 0.05


def _led_gamut_adjust(color: Color) -> Color:
    """Map `color` into the band this hardware can actually render.

    Hue is preserved exactly. Saturation is pinned near maximum and
    lightness clamped into the readable range -- see the calibration table
    above for why those two constraints, and why they are constraints
    rather than preferences.

    Achromatic colours are exempt: a grey has no hue to preserve, so it
    keeps its own saturation (zero) and only has its lightness clamped.
    """
    h, l, s = colorsys.rgb_to_hls(*(c / 255 for c in color))

    if s < LED_ACHROMATIC_EPSILON:
        # Fully exempt. Keeping a dark grey dark is synthesis's job, not
        # this mapper's -- clamping here would override a user's explicit
        # choice for no gain.
        return color

    # A floor, never a ceiling: a fully saturated colour already reads
    # correctly and must not be dulled toward the floor.
    new_s = max(s, LED_SATURATION)
    new_l = min(max(l, LED_MIN_LIGHTNESS), LED_MAX_LIGHTNESS)

    if (new_l, new_s) == (l, s):
        return color
    r, g, b = colorsys.hls_to_rgb(h, new_l, new_s)
    return (round(r * 255), round(g * 255), round(b * 255))


# -- keeping a whole list of gamut-adjusted colours mutually distinct ------
#
# `palette.synthesize`'s MIN_DISTANCE guarantee is calibrated in the
# pre-floor world: several same-hue tonal variants below the floor often
# carry part of their separation *in their own differing saturation* (a
# darker rung of a given hue naturally reaches higher chroma before
# clipping) as well as in lightness. `_led_gamut_adjust` clamps every one
# of them up to the *same* flat LED_SATURATION_FLOOR independently, which
# can erase the saturation-based part of that separation and leave the
# lightness-based part alone to carry more than it was ever sized for —
# observed directly on Blackgold's own six palette-mode region colours,
# where two floor-lifted siblings land under MIN_DISTANCE apart post-floor
# despite clearing it comfortably pre-floor. This is a second-order
# consequence of the floor, not a defect in `palette.synthesize` itself, so
# it's repaired here, once, on the finished list — not by changing that
# module's own (still pre-floor) distinctness search.
#
# Colours the floor left untouched (already at or above the floor) are
# never moved — "already-saturated colour is left alone" holds absolutely,
# not just "approximately", even when a *different*, floor-lifted sibling
# is what needed the room. Only floor-lifted colours are nudged, and only
# in lightness (same hue, same floor-lifted saturation) — walking a
# lightness ladder across [MIN_LIGHTNESS, MAX_LIGHTNESS], nearest-to-
# original first, the same greedy "first candidate that clears
# MIN_DISTANCE" strategy `palette.synthesize` itself uses for its own
# lightness rungs (see lib/palette.py's `_RUNG_COUNT` comment for why 16
# steps).
_RESPACE_LIGHTNESS_STEPS = 16


def _lightness_candidates_by_proximity(seed_lightness: float) -> list[float]:
    steps = [
        LED_MIN_LIGHTNESS
        + (LED_MAX_LIGHTNESS - LED_MIN_LIGHTNESS) * i / (_RESPACE_LIGHTNESS_STEPS - 1)
        for i in range(_RESPACE_LIGHTNESS_STEPS)
    ]
    return sorted(steps, key=lambda l: abs(l - seed_lightness))


# Hue is the primary axis this hardware gives us. A 27-degree spread was
# confirmed by eye to read as three distinct but same-family colours
# (orange / gold / yellow), so respacing stays well inside that: far enough
# to separate two colours, never far enough to leave the family.
_RESPACE_HUE_NUDGES = (0.0, 8.0, -8.0, 14.0, -14.0, 20.0, -20.0)


def _adjust_and_respace(raw_colors: Sequence[Color]) -> list[Color]:
    adjusted = [_led_gamut_adjust(c) for c in raw_colors]
    lifted = [adjusted[i] != raw_colors[i] for i in range(len(raw_colors))]

    finalized: list[Color | None] = [
        color if not was_lifted else None for color, was_lifted in zip(adjusted, lifted)
    ]

    for i, was_lifted in enumerate(lifted):
        if not was_lifted:
            continue
        color = adjusted[i]
        others = [c for c in finalized if c is not None]
        if all(palette.distance(color, c) >= palette.MIN_DISTANCE for c in others):
            finalized[i] = color
            continue
        h, l, s = colorsys.rgb_to_hls(*(c / 255 for c in color))
        best = color
        found = False
        for nudge in _RESPACE_HUE_NUDGES:
            trial_h = ((h * 360 + nudge) % 360) / 360.0
            for trial_l in _lightness_candidates_by_proximity(l):
                r, g, b = colorsys.hls_to_rgb(trial_h, trial_l, s)
                candidate = (round(r * 255), round(g * 255), round(b * 255))
                if all(palette.distance(candidate, c) >= palette.MIN_DISTANCE for c in others):
                    best = candidate
                    found = True
                    break
            if found:
                break
        finalized[i] = best

    assert all(c is not None for c in finalized)
    return finalized


# -- layered mode's strip colour, when the theme has no `muted` ------------
#
# `muted` is optional in the Omarchy theme contract; when it's missing, the
# strip used to fall back to a hardcoded #333333 — a colour found nowhere
# in the theme, the exact "invents a colour the theme never specified"
# defect this codebase exists to eliminate everywhere else (see
# lib/palette.py). `layered`'s whole point is a strip visibly distinct from
# the keyboard, so the fallback instead derives a same-hue,
# same-saturation, lower-lightness relative of `primary`: still
# recognisably the theme's own colour (and itself still subject to the LED
# gamut floor above, same as every other emitted colour), just a shade the
# theme author didn't have to name.
STRIP_LIGHTNESS_DROP = 0.30


def _lightness_variant(primary: Color, lightness: float) -> Color:
    """`primary` at a different HLS lightness, hue and saturation preserved."""
    h, _, s = colorsys.rgb_to_hls(*(c / 255 for c in primary))
    r, g, b = colorsys.hls_to_rgb(h, lightness, s)
    return (round(r * 255), round(g * 255), round(b * 255))


def _derive_strip_color(primary: Color) -> Color:
    """A same-hue-and-saturation relative of `primary`, used for the
    layered-mode strip when the theme defines no `muted` colour.

    Darker is tried first — STRIP_LIGHTNESS_DROP below `primary`, clamped
    to `palette.MIN_LIGHTNESS` so it never reads as an off LED — since a
    dimmer, recessed strip is the obvious reading of "layered". That
    candidate is only kept if it and `primary` still clear MIN_DISTANCE
    *after* both pass through `_led_gamut_adjust` — the same floor they'll
    each actually get at emission, which is what determines whether they
    read as different colours on the hardware, not their raw HLS distance.
    A `primary` already close enough to MIN_LIGHTNESS that "darker" has
    nowhere to go clamps to (near-)MIN_LIGHTNESS same as `primary` might,
    and the gamut floor's own lightness-preserving compensation (see
    `_led_gamut_adjust`) can then pull both of them to the very same
    value — so when that happens, lighter is used instead, keeping the
    strip pushed *away* from the keyboard colour rather than converging on
    it. Real theme accent colours are essentially never dark enough to hit
    this path; it exists for the rare one that is.
    """
    _, l, _ = colorsys.rgb_to_hls(*(c / 255 for c in primary))
    darker = _lightness_variant(primary, max(palette.MIN_LIGHTNESS, l - STRIP_LIGHTNESS_DROP))
    if palette.distance(_led_gamut_adjust(primary), _led_gamut_adjust(darker)) >= palette.MIN_DISTANCE:
        return darker
    return _lightness_variant(primary, min(palette.MAX_LIGHTNESS, l + STRIP_LIGHTNESS_DROP))


# -- colour-cycling effects need separation, not coherence ----------------
#
# `color-change`, `color-pulse`, `color-wave` and `smooth` express
# themselves *entirely* through the colour changing over time -- unlike
# `ripple` or `rain`, which move spatially and look alive regardless. After
# LED gamut mapping the synthesised palette sits inside a narrow hue band
# (~16 degrees on a real theme), which is right for region banding but
# leaves a colour cycle with nothing visible to cycle through. Verified on
# hardware: the same effect with two contrasting colours pulses obviously.
#
# Widening the palette is the wrong fix -- that is what put purple and
# green on a gold theme. Instead these effects get a *subset* of the same
# palette, greedily chosen for maximum mutual distance, so the cycle is
# visible while every colour still came from the theme.
CYCLING_EFFECTS = ("color-change", "color-pulse", "color-wave", "smooth")

CYCLING_COLOR_COUNT = 3


def _most_separated(colors: Sequence[Color], count: int) -> list[Color]:
    """Greedily pick `count` colours that are as far apart as possible."""
    if len(colors) <= count:
        return list(colors)
    pairs = [
        (palette.distance(a, b), i, j)
        for i, a in enumerate(colors)
        for j, b in enumerate(colors)
        if i < j
    ]
    _, i, j = max(pairs)
    chosen = [colors[i], colors[j]]
    while len(chosen) < count:
        remaining = [c for c in colors if c not in chosen]
        if not remaining:
            break
        chosen.append(max(remaining, key=lambda c: min(palette.distance(c, p) for p in chosen)))
    return chosen


def base_color(values: dict, colors: dict, keyboard_color: Color | None = None) -> Color:
    """The colour a mode paints with.

    Precedence: an explicit override always wins outright; otherwise the
    theme author's `keyboard.rgb` choice (if the theme ships one); otherwise
    the theme's accent colour; otherwise plain white.
    """
    override = values.get("override")
    if override:
        return theme.parse_hex(str(override), "override")
    if keyboard_color is not None:
        return keyboard_color
    return theme.rgb(colors, "accent", fallback=(255, 255, 255))


def build(values: dict, colors: dict, keyboard_color: Color | None = None) -> list[bytes]:
    """Build the effect blobs for the configured mode.

    Every colour handed to `spectrum.build_effect` below has passed through
    `_led_gamut_adjust` first — this is the point of emission (nothing else
    in this codebase talks to the device), so it's the one place that floor
    has to be applied, and it is applied uniformly across all four modes.
    Colour *selection* (which theme anchors to use, how `palette.synthesize`
    spreads variants, how the strip is derived) all still happens on the
    theme's own raw bytes; only the final, already-chosen colours are
    adapted for hardware.
    """
    mode = values["mode"]
    raw_primary = base_color(values, colors, keyboard_color)
    primary = _led_gamut_adjust(raw_primary)

    if mode == "accent":
        return [
            spectrum.build_effect(
                1, spectrum.EFFECTS["static"], [primary], layout.ALL_KEYS
            )
        ]

    if mode == "layered":
        muted = colors.get("muted")
        raw_strip = (
            theme.parse_hex(muted, "muted") if muted else _derive_strip_color(raw_primary)
        )
        strip = _led_gamut_adjust(raw_strip)
        return [
            spectrum.build_effect(
                1, spectrum.EFFECTS["static"], [primary], layout.KEYBOARD_KEYS
            ),
            spectrum.build_effect(
                2, spectrum.EFFECTS["static"], [strip], layout.STRIP_KEYS
            ),
        ]

    if mode == "effect":
        effect_name = values["effect"]
        # An override pins one explicit colour, same as every other mode.
        # Otherwise feed the controller's animation a synthesised palette
        # instead of a single colour — most of these effects are designed to
        # cycle through several colours and look flat given just one. A
        # theme with all six named colours gets them back unchanged from
        # synthesis; a sparse theme (most user-installed ones) gets colours
        # derived from its other anchors instead of `primary` repeated six
        # times. Either way, the LED gamut floor is applied last, per colour.
        raw_effect_colors = (
            [raw_primary]
            if values.get("override")
            else palette.synthesize(colors, len(PALETTE_NAMES), raw_primary)
        )
        effect_colors = _adjust_and_respace(raw_effect_colors)
        if effect_name in CYCLING_EFFECTS and not values.get("override"):
            # A cycle needs colours far enough apart to read as a change;
            # an override is an explicit single-colour choice and is left
            # alone.
            effect_colors = _most_separated(effect_colors, CYCLING_COLOR_COUNT)
        params = spectrum.effect_params(effect_name, values["speed"])
        return [
            spectrum.build_effect(
                1,
                spectrum.EFFECTS[effect_name],
                effect_colors,
                layout.ALL_KEYS,
                **params,
            )
        ]

    if mode == "palette":
        # One synthesised colour per region — a theme with all six named
        # colours gets them back unchanged from synthesis; a sparse theme
        # gets colours derived from its other anchors instead of `primary`
        # repeated for every region. The strip takes the primary colour.
        raw_region_colors = palette.synthesize(colors, len(layout.REGION_ORDER), raw_primary)
        region_colors = _adjust_and_respace(raw_region_colors)
        effects = []
        for index, region in enumerate(layout.REGION_ORDER):
            color = region_colors[index]
            effects.append(
                spectrum.build_effect(
                    index + 1,
                    spectrum.EFFECTS["static"],
                    [color],
                    layout.REGIONS[region],
                )
            )
        effects.append(
            spectrum.build_effect(
                len(effects) + 1,
                spectrum.EFFECTS["static"],
                [primary],
                layout.STRIP_KEYS,
            )
        )
        return effects

    raise ValueError(f"unknown mode {mode!r}")
