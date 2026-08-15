"""Command line interface. QML and hooks call this; nothing else talks to the device."""

import argparse
import json
import sys
from contextlib import contextmanager

from . import config, layout, render, setup, spectrum, theme, udev

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_NO_DEVICE = 3


@contextmanager
def _default_device():
    with spectrum.HidIo() as io:
        yield spectrum.Device(io)


def apply(values: dict, colors: dict, device, keyboard_color=None) -> None:
    """Push the configured mode to the hardware."""
    effects = render.build(values, colors, keyboard_color)  # pure; nothing has touched the device yet
    device.select_profile(values["profile"])  # own the slot before the first write
    # brightness is opt-in: None ("not managed", the default) leaves whatever
    # level the user already has on the hardware alone instead of stomping
    # it to a default every apply.
    if values["brightness"] is not None:
        device.set_brightness(values["brightness"])
    device.write_effects(values["profile"], effects)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="omarchy-legion-rgb")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("apply", help="write the current config to the hardware")
    sub.add_parser("status", help="print resolved config and theme as JSON")

    udev_parser = sub.add_parser("install-udev", help="install the hidraw access rule")
    udev_parser.add_argument(
        "--pkexec",
        action="store_true",
        help="use pkexec instead of sudo (for the GUI-triggered notification action; no terminal to prompt in)",
    )

    sub.add_parser(
        "setup",
        help="idempotent first-run install: hooks, menu row, device check (run automatically on first plugin load)",
    )

    mode = sub.add_parser("mode", help="set the mapping mode")
    mode.add_argument("value", choices=config.MODES)

    color = sub.add_parser("color", help="set or clear the manual override")
    color.add_argument("value", help="#rrggbb, or 'clear'")

    brightness = sub.add_parser(
        "brightness", help="set brightness 0-9, or 'auto' to leave hardware brightness alone"
    )
    brightness.add_argument("value", help="0-9, or 'auto' to stop managing brightness")

    effect = sub.add_parser("effect", help="set the animated effect")
    effect.add_argument("value", choices=spectrum.ANIMATED_EFFECTS)
    effect.add_argument("speed", nargs="?", type=int, default=None)

    return parser


def main(argv=None, home=None, device_factory=None) -> int:
    parser = _parser()
    try:
        args = parser.parse_args(argv if argv is not None else sys.argv[1:])
    except SystemExit as exc:
        return EXIT_USAGE if exc.code is None else int(exc.code)

    if args.command == "install-udev":
        code = udev.install(elevate="pkexec" if args.pkexec else "sudo")
        if code == 0:
            # This is what actually resolves a "device not writable"
            # problem — including via the notification's own click action
            # (install-udev --pkexec) — so it's where the stale
            # already-notified record must be cleared. See
            # lib/setup.py: clear_notified().
            setup.clear_notified(home=home)
        return code

    if args.command == "setup":
        code, summary = setup.run(home=home)
        print(summary)
        return code

    changes = {}
    if args.command == "mode":
        changes["mode"] = args.value
    elif args.command == "color":
        changes["override"] = None if args.value == "clear" else args.value
    elif args.command == "brightness":
        if args.value == "auto":
            changes["brightness"] = None
        else:
            try:
                changes["brightness"] = int(args.value)
            except ValueError:
                print(
                    f"brightness must be an integer 0-9, or 'auto', got {args.value!r}",
                    file=sys.stderr,
                )
                return EXIT_USAGE
    elif args.command == "effect":
        changes["effect"] = args.value
        if args.speed is not None:
            changes["speed"] = args.speed

    try:
        values = config.update(home=home, **changes) if changes else config.load(home=home)
    except config.InvalidConfig as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_USAGE

    try:
        colors = theme.load(theme.colors_path(home=home))
    except theme.ThemeNotFound as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_USAGE
    keyboard_color = theme.keyboard_rgb(home=home)

    if args.command == "status":
        # "effects" is the canonical list of animated effect names, straight
        # from spectrum.ANIMATED_EFFECTS — the QML picker reads it from here
        # rather than keeping its own hardcoded copy that could silently
        # drift out of sync.
        print(json.dumps(
            {**values, "accent": colors.get("accent"), "effects": list(spectrum.ANIMATED_EFFECTS)},
            indent=2,
        ))
        return EXIT_OK

    if not values["enabled"]:
        return EXIT_OK

    factory = device_factory or _default_device
    try:
        result = factory()
        if hasattr(result, "__enter__"):
            with result as device:
                apply(values, colors, device, keyboard_color)
        else:
            apply(values, colors, result, keyboard_color)
    except spectrum.DeviceNotFound as exc:
        print(
            f"{exc}\nIf the controller is present, run: omarchy-legion-rgb install-udev",
            file=sys.stderr,
        )
        return EXIT_NO_DEVICE
    except layout.UnknownKeycodeError:
        raise  # implementation invariant, not user error — must not be masked
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_USAGE
    return EXIT_OK
