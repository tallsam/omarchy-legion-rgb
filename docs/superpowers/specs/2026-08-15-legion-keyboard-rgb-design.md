# Omarchy Legion RGB — Design

Date: 2026-08-15
Status: approved for implementation planning

## Purpose

An Omarchy plugin that drives the Lenovo Legion Spectrum keyboard lighting on
this machine, following the active Omarchy theme automatically and offering a
picker for manual control.

## Verified hardware facts

All of the following were confirmed on the target machine during a feasibility
spike, not assumed from documentation.

| Fact | Value |
| --- | --- |
| Machine | Lenovo Legion Pro 7 16IRX8 |
| Controller | ITE 8258, USB `048d:c988`, exposed at `/dev/hidraw0` |
| Transport | HID feature reports, report ID `0x07`, 960 bytes |
| Request header | `[0x07, op, 0xC0, 0x03]` |
| Keyboard LEDs | 101, keycodes `0x0001`–`0x00a7` |
| Front strip LEDs | 6, keycodes `0x01f5`–`0x01fa` |
| Lid logo | **none** — `0x05dd` is accepted but stays dark |
| Profile slots | 7, cycled by Fn+Space, selected via op `0xC8` |

Operations in use: `0xC8` profile change, `0xCA` profile read, `0xCB` effect
write, `0xCC` effect read, `0xCE` brightness set, `0xCD` brightness read,
`0xC4` matrix dimensions, `0xD1` compatibility.

Two behaviours discovered the hard way and treated as constraints:

1. **Effect writes land in whichever profile slot is currently selected.** A
   naive write silently destroys a user's saved profile. During the spike this
   overwrote slot 2.
2. **Unknown keycodes are not cleanly rejected.** Sending keycodes the model
   does not have causes colour to bleed across the whole surface rather than
   erroring. Only verified keycodes may ever be sent.

`0xC5` (KEY_PAGE) returns a stale buffer on repeated reads and could not be
parsed reliably; the physical row/column map is therefore an open item (see
Risks).

`lenovolegionlinux` is installed on this machine but is irrelevant — it exposes
only `platform::ylogo` and `platform::ioport`, nothing for the keyboard.

## Goals

- Keyboard and front strip follow the active Omarchy theme, updating on theme
  change without user action.
- Four selectable mapping modes, chosen from a picker or the CLI.
- Manual colour override that bypasses the theme.
- Never disturb the user's other hardware profiles.

## Non-goals

- Lid logo control (no such hardware on this model).
- Audio-reactive or screen-mirroring effects (`0xA1` Aurora). Possible later;
  they require a daemon, which this design deliberately avoids.
- Supporting other Legion models. The layout table is specific to the 16IRX8.
  Model detection should fail loudly rather than guess.

## Architecture

Three library modules with no Omarchy or UI knowledge below the top layer, so
the CLI and the theme hook work when the Quickshell process is not running —
which is the case at boot and during a shell restart.

```
lib/spectrum.py   device discovery, feature get/set, effect builder,
                  profile switching, brightness. Pure protocol.
lib/theme.py      reads colors.toml, resolves named colours
lib/layout.py     this model's verified keycode sets and regions
```

Everything above is a thin caller:

- `bin/*` scripts drive the libraries and own all user-facing behaviour.
- QML shells out to `bin/*`; it never talks to the device.
- The theme hook calls `bin/omarchy-legion-rgb apply`.

No daemon. Because the plugin owns a dedicated profile slot, the hardware holds
the state between invocations.

### Theme colour source

`~/.local/state/omarchy/current/theme/colors.toml`, falling back to
`~/.config/omarchy/current/theme/colors.toml`.

This matters: Omarchy 4 moved theme state to `~/.local/state/omarchy/`, but the
older `~/.config/` path still exists on this machine populated with generated
per-app files and **no** `colors.toml`. A hook written against the documented
path finds nothing and fails silently. The path was confirmed by reading
`currentThemePath` in `/usr/share/omarchy/shell/Commons/Color.qml`.

Relevant keys: `mode`, `accent`, `muted`, `selection`, `background`,
`foreground`, and the named palette (`red`, `green`, `blue`, …).

## Profile slot discipline

The plugin owns **slot 7** and writes only there. Applying is always:

1. `0xC8` → select slot 7
2. sleep 200 ms — the slot switch is not synchronous, and writing immediately
   after it was observed landing in the previous slot
3. `0xCB` → write the effect set

Slots 1–6 are never written, so Fn+Space continues to cycle the user's own
profiles. The owned slot is configurable in case 7 is wanted for something else.

## Mapping modes

All four are a single `0xCB` write. `effect` mode is animated by the controller
itself, so no mode carries a runtime cost.

| Mode | Keyboard | Front strip |
| --- | --- | --- |
| `accent` | `accent` | `accent` |
| `layered` | `accent` | `muted` |
| `palette` | named colours across key regions | `accent` |
| `effect` | hardware effect driven by `accent` | same effect, same colour, emitted as one effect entry covering both keycode sets |

Effect types available for `effect` mode: `color-pulse` (4), `color-wave` (5),
`smooth` (6), `rain` (7), `ripple` (8), `rainbow-wave` (2). Static is type 11
and is what the first three modes use.

`override` pins an explicit colour and replaces `accent` in whichever mode is
selected. Setting it does not change the mode.

`palette` mode depends on the physical key map — see Risks.

## Configuration

`~/.config/omarchy/legion-rgb.json`, owned by the plugin and read/written by
both the QML and the CLI:

```json
{
  "enabled": true,
  "followTheme": true,
  "mode": "accent",
  "effect": "color-pulse",
  "speed": 2,
  "brightness": 9,
  "override": null,
  "profile": 7
}
```

Deliberately not stored in `shell.json`: the boot hook must read it before the
shell exists. The bar widget's manifest `schema` block surfaces the same fields
and writes through to this file, so the settings UI stays consistent with the
CLI.

## Lifecycle

| Trigger | Hook | Action |
| --- | --- | --- |
| Theme change | `theme-set.d/` | re-apply current mode with new colours |
| Desktop start | `post-boot.d/` | re-assert slot, brightness, effect |

Hooks are installed with `omarchy hook install`, and the installer is
idempotent. Resume-from-suspend is not handled initially — the controller is
expected to retain state. If testing shows otherwise, add a systemd sleep hook.

## User interface

**CLI** — `bin/omarchy-legion-rgb` dispatching subcommands:

```
apply                    write current config to hardware
mode <name>              set mapping mode
color <#rrggbb|clear>    set or clear manual override
brightness <0-9>         set brightness
effect <name> [speed]    set effect type for effect mode
status                   print resolved config and device state
install-udev             install the udev rule
```

Individual `omarchy-legion-rgb-*` scripts back each subcommand, matching the
convention in `taxin.cursor-style`.

**Menu picker** — a Quickshell overlay modelled on `CursorStyle.qml`: pick mode,
effect, brightness, and override colour. Registers a row in the Omarchy menu via
an install script that copies a companion entry script into
`~/.config/omarchy/extensions/`, so the row cleans itself up if the plugin is
disabled — the pattern `taxin.cursor-style` uses.

**Bar widget** — optional, off by default, added or removed through normal
Omarchy bar configuration. Shows a small indicator tinted to the current colour;
clicking opens the picker.

Manifest declares both entry points:

```json
{
  "schemaVersion": 1,
  "id": "sam.legion-rgb",
  "kinds": ["overlay", "bar-widget"],
  "entryPoints": {
    "overlay": "LegionRgb.qml",
    "barWidget": "LegionRgbWidget.qml"
  }
}
```

## Repository layout

`/home/sam/code/omarchy-legion-rgb`, symlinked to
`~/.config/omarchy/plugins/sam.legion-rgb` so edits hot-reload.

```
manifest.json
LegionRgb.qml
LegionRgbWidget.qml
bin/
lib/
hooks/theme-set  hooks/post-boot
udev/99-legion-spectrum.rules
test/
README.md
```

The udev rule ships with the repo and is installed by `install-udev`, so the
plugin is reproducible on a fresh machine rather than depending on the rule
installed by hand during the spike.

```
KERNEL=="hidraw*", ATTRS{idVendor}=="048d", ATTRS{idProduct}=="c988", \
  MODE="0660", GROUP="input", TAG+="uaccess"
```

## Testing

Byte-building is pure and gets real unit tests, developed test-first:

- `build_effect` against captured known-good packets. A verified `0xCC` capture
  from the device is available as a fixture.
- `theme.py` against real `colors.toml` files, including a theme missing
  `colors.toml` and a v3-vs-v4 path difference.
- `layout.py` region grouping, and an assertion that no unverified keycode can
  ever be emitted — this guards the colour-bleed constraint.

Device I/O sits behind a seam so the suite runs without hardware. Hardware
verification is a short manual checklist per mode; QML is verified by hand.

## Risks and open items

**Physical key map is unknown.** `0xC5` returns stale buffers on repeat reads;
rows 0 and 1 parsed plausibly as row-major `<col> <keycode_lo> <keycode_hi>`
triplets over the 8×20 matrix `0xC4` reports, but rows 2–7 returned byte
identical data. `palette` mode needs this map. First implementation task is to
retry `0xC5` with settling delays between requests and validate by lighting one
row at a time. If it stays unreliable, fall back to grouping by keycode bands —
which are already known to run roughly row-major — and accept coarser regions.

**Slot 2 was overwritten during the spike** and the user's custom blue profile
is not recoverable from a capture. Not a blocker; noted so it is not
rediscovered later as a bug.

**Model specificity.** The keycode tables are for the 16IRX8. `layout.py` should
check the USB product ID and refuse to run on anything else rather than send
keycodes that would bleed colour across an unknown device.
