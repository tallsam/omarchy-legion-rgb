"""Turns a config plus a theme palette into Spectrum effect blobs."""

from . import layout, palette, spectrum, theme

Color = tuple[int, int, int]

# Used when a theme omits `muted` — dim neutral rather than an invented hue.
STRIP_FALLBACK: Color = (0x33, 0x33, 0x33)

# Theme's named colours, in a fixed rainbow-ish order so a multi-colour
# effect reads as deliberate rather than shuffled. Shared by `palette` mode
# (one colour per key region) and `effect` mode (the full list handed to the
# controller's own animation). Re-exported from lib.palette, which owns the
# synthesis those two modes now use.
PALETTE_NAMES = palette.PALETTE_NAMES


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
    """Build the effect blobs for the configured mode."""
    mode = values["mode"]
    primary = base_color(values, colors, keyboard_color)

    if mode == "accent":
        return [
            spectrum.build_effect(
                1, spectrum.EFFECTS["static"], [primary], layout.ALL_KEYS
            )
        ]

    if mode == "layered":
        strip = theme.rgb(colors, "muted", fallback=STRIP_FALLBACK)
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
        # theme with all six named colours gets them back unchanged; a
        # sparse theme (most user-installed ones) gets colours derived from
        # its other anchors instead of `primary` repeated six times.
        effect_colors = (
            [primary]
            if values.get("override")
            else palette.synthesize(colors, len(PALETTE_NAMES), primary)
        )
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
        # colours gets them back unchanged; a sparse theme gets colours
        # derived from its other anchors instead of `primary` repeated for
        # every region. The strip takes the primary colour.
        region_colors = palette.synthesize(colors, len(layout.REGION_ORDER), primary)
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
