"""Turns a config plus a theme palette into Spectrum effect blobs."""

from . import layout, spectrum, theme

Color = tuple[int, int, int]

# Used when a theme omits `muted` — dim neutral rather than an invented hue.
STRIP_FALLBACK: Color = (0x33, 0x33, 0x33)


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
        return [
            spectrum.build_effect(
                1,
                spectrum.EFFECTS[values["effect"]],
                [primary],
                layout.ALL_KEYS,
                speed=values["speed"],
            )
        ]

    if mode == "palette":
        # One named theme colour per region, cycling if the theme has fewer
        # colours than regions. The strip takes the primary colour.
        names = ("red", "yellow", "green", "cyan", "blue", "magenta")
        effects = []
        for index, region in enumerate(layout.REGION_ORDER):
            color = theme.rgb(colors, names[index % len(names)], fallback=primary)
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
