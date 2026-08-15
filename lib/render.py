"""Turns a config plus a theme palette into Spectrum effect blobs."""

from . import layout, spectrum, theme

Color = tuple[int, int, int]

# Used when a theme omits `muted` — dim neutral rather than an invented hue.
STRIP_FALLBACK: Color = (0x33, 0x33, 0x33)


def base_color(values: dict, colors: dict) -> Color:
    """The colour a mode paints with: an explicit override, else theme accent."""
    override = values.get("override")
    if override:
        text = str(override).lstrip("#")
        return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))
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
        raise NotImplementedError("palette mode arrives with the key-region map")

    raise ValueError(f"unknown mode {mode!r}")
