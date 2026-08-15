"""Turns a config plus a theme palette into Spectrum effect blobs."""

from . import layout, spectrum, theme

Color = tuple[int, int, int]

# Used when a theme omits `muted` — dim neutral rather than an invented hue.
STRIP_FALLBACK: Color = (0x33, 0x33, 0x33)

# Theme's named colours, in a fixed rainbow-ish order so a multi-colour
# effect reads as deliberate rather than shuffled. Shared by `palette` mode
# (one colour per key region) and `effect` mode (the full list handed to the
# controller's own animation).
PALETTE_NAMES = ("red", "yellow", "green", "cyan", "blue", "magenta")


def base_color(values: dict, colors: dict) -> Color:
    """The colour a mode paints with: an explicit override, else theme accent."""
    override = values.get("override")
    if override:
        return theme.parse_hex(str(override), "override")
    return theme.rgb(colors, "accent", fallback=(255, 255, 255))


def build(values: dict, colors: dict) -> list[bytes]:
    """Build the effect blobs for the configured mode."""
    mode = values["mode"]
    primary = base_color(values, colors)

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
        # Otherwise feed the controller's animation the theme's full named
        # palette instead of a single colour — most of these effects are
        # designed to cycle through several colours and look flat given just
        # one.
        effect_colors = (
            [primary]
            if values.get("override")
            else [theme.rgb(colors, name, fallback=primary) for name in PALETTE_NAMES]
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
        # One named theme colour per region, cycling if the theme has fewer
        # colours than regions. The strip takes the primary colour.
        effects = []
        for index, region in enumerate(layout.REGION_ORDER):
            color = theme.rgb(colors, PALETTE_NAMES[index % len(PALETTE_NAMES)], fallback=primary)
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
