# Legion RGB

An Omarchy plugin that drives the keyboard and front-strip lighting on a
Lenovo Legion Pro 7 16IRX8, following the active Omarchy theme automatically
and offering a picker for manual control.

There is no daemon. The plugin owns a dedicated hardware profile slot, so the
controller itself holds the lighting state between invocations — a CLI call
writes it once and the keyboard keeps showing it until the next call, a theme
change, or a reboot.

## Verified hardware

Everything below was read off this specific machine, not assumed from a
datasheet:

| Fact | Value |
| --- | --- |
| Machine | Lenovo Legion Pro 7 16IRX8 |
| Controller | ITE 8258, USB `048d:c988`, exposed at `/dev/hidraw0` |
| Keyboard LEDs | 101, keycodes `0x0001`–`0x00a7` |
| Front strip LEDs | 6, keycodes `0x01f5`–`0x01fa` |
| Lid logo | **none on this model.** Keycode `0x05dd` is accepted by the controller but stays dark — there is no logo LED to light. |
| Hardware profile slots | 7, cycled on the keyboard with Fn+Space |

Two behaviours were discovered the hard way and are treated as hard
constraints throughout the code, not just documentation:

- **The controller does not reject unknown keycodes.** Sending one outside
  the verified set does not error — it bleeds colour across the whole
  keyboard surface instead. `lib/layout.py` keeps the only two verified
  keycode tables (keyboard, strip) and `layout.validate()` refuses anything
  else before it can reach the device. Every effect-building path in
  `lib/render.py` and `lib/spectrum.py` goes through it.
- **Effect writes land in whichever profile slot is currently selected**,
  and slot switches are not synchronous — writing immediately after
  selecting a slot was observed landing in the *previous* slot. See
  [Slot ownership](#slot-ownership-why-the-plugin-only-touches-slot-7) below.

`lenovolegionlinux` may also be installed on this machine; it is unrelated to
this plugin. It exposes `platform::ylogo` and `platform::ioport`, neither of
which does anything for the keyboard controller this plugin talks to.

## Slot ownership: why the plugin only touches slot 7

The keyboard has 7 hardware profile slots, cycled by Fn+Space independently
of any software running. **The plugin owns slot 7 and only slot 7** — every
write goes through `legion-rgb.json`'s `profile` field, which defaults to
`7` and is validated to stay in `1`–`7`, but nothing in normal operation
ever changes it away from `7`.

This matters because slots 1–6 are the user's own saved profiles, and a
stray write silently destroys whichever one is currently selected — there is
no confirmation, no undo, and no way to tell from the hardware afterwards
that anything was overwritten. This happened during development: an early,
less careful version of the apply path overwrote slot 2 and the profile that
had been there was not recoverable from any capture taken before.

Guarded by:

- `select_profile()` in `lib/spectrum.py` validates the profile number is
  `1`–`7` and sleeps 200ms after switching before any write, because the
  switch is not synchronous.
- `config.validate()` in `lib/config.py` rejects a `profile` value outside
  `1`–`7`.
- Nothing in the CLI, hooks, or QML ever passes a profile other than the
  configured one. If you want the plugin to use a different slot, edit
  `profile` in `~/.config/omarchy/legion-rgb.json` — but do it deliberately,
  and expect whatever was in that slot to be gone afterwards.

## Install

The plugin lives in this repository and is used by Omarchy through a symlink
into its plugin directory — edits here take effect without reinstalling.

```bash
# 1. Symlink the plugin into place
ln -s "$(pwd)" ~/.config/omarchy/plugins/sam.legion-rgb

# 2. Tell the running shell about the plugin dropped in by hand, then enable it
omarchy-shell shell rescanPlugins
omarchy plugin enable sam.legion-rgb
```

That's the whole install. The plugin sets itself up the first time its QML
loads: `LegionRgb.qml` runs `omarchy-legion-rgb setup` once — guarded by a
marker at `~/.local/state/omarchy-legion-rgb/setup-v1`, checked in QML
before anything is spawned, so every start after the first costs nothing.
`setup` installs the theme-change and boot hooks, adds the picker to the
Omarchy menu (Style > Legion RGB), and checks whether the logged-in user can
already write to the hidraw device. If not — the common case on a machine
that's never run `install-udev` — it sends a desktop notification; clicking
it runs the udev install via `pkexec`, which prompts graphically for a
password. See [`setup` and the permission notification](#setup-and-the-permission-notification)
below for exactly what that does and doesn't cover.

Step 2 is the platform's documented procedure for a hand-installed plugin
(`/usr/share/omarchy/shell/README.md`, "Installing by hand"): a plugin
placed directly under `~/.config/omarchy/plugins/<id>/` isn't in the shell's
in-memory registry until `rescanPlugins` walks the directory again, and
`omarchy plugin enable <id>` is what actually records the id in
`shell.json` (over IPC as `enablePlugin`, which calls
`PluginRegistry.setEnabled(id, true, placement)` directly — it errors only
if the id is unknown or a `--before`/`--after` placement target doesn't
exist, and otherwise enables unconditionally). `shell toggle <id>` looks
like it would work but doesn't: it calls `summon()`, which checks whether
the id is *already* enabled first and, for a plugin `shell.json` doesn't
know about yet, only logs a warning to the shell's own process log and
returns without enabling anything — no error surfaces to the terminal, so
this is easy to get wrong silently. Confirmed by reading
`services/PluginRegistry.qml` (`isEnabled`/`setEnabled`) and `shell.qml`'s
`summon`/`toggle`/`enablePlugin` IPC handlers directly, not just the docs.

Step 1 (`ln -s`) is not idempotent — it fails with "File exists" on a second
run; if you need to redo it, `rm` the existing symlink first. Step 2
(enable) is effectively idempotent in outcome (enabling an already-enabled
plugin is a no-op), though `rescanPlugins` re-walks and hot-reloads every
run rather than skipping work.

### `setup` and the permission notification

`setup` (`lib/setup.py`) is what step 2 above triggers automatically, and is
also runnable by hand: `./bin/omarchy-legion-rgb setup`. It's idempotent —
rerunning it, on its own or via a fresh plugin load after bumping the marker
name, is always safe and leaves exactly one copy of whatever it installs —
and it shells out to the same installer scripts documented in [Manual
install](#manual-install-escape-hatches) below rather than duplicating their
logic.

It exits `0` once hooks and the menu row are installed, even if the udev
rule is still missing — that part isn't something `setup` can fix silently,
since granting hidraw access needs a password prompt a headless first-load
call has no terminal to show. Instead, when the device is present but not
writable, `setup` sends a critical desktop notification with a one-click
action (via `omarchy-notification-send --exec`, the same mechanism Omarchy's
own first-run invites use — see
`/usr/share/omarchy/install/user/first-run/setup-fingerprint.hook`):
clicking the notification runs `omarchy-legion-rgb install-udev --pkexec`,
which prompts graphically through `pkexec` rather than needing a terminal
for `sudo`. If the device doesn't match `048d:c988` at all (wrong machine,
or the kernel driver hasn't bound yet), no notification is sent — there's
nothing to grant permission on.

### Manual install (escape hatches)

The individual steps `setup` performs stay available on their own — useful
to run one ahead of first load, retry one that failed, or skip waiting for
the notification:

```bash
./bin/omarchy-legion-rgb install-udev          # grant hidraw access (sudo; --pkexec for a GUI prompt)
./bin/omarchy-legion-rgb-install-hooks         # theme-change and boot hooks
./bin/omarchy-legion-rgb-menu-install          # Style > Legion RGB menu row
```

Each is idempotent and has a `--remove`/`--uninstall` counterpart for
`install-hooks` and `menu-install`; the udev rule is removed with `sudo rm
/etc/udev/rules.d/99-legion-spectrum.rules`.

### The bar widget will be placed automatically

`manifest.json` declares `"kinds": ["overlay", "bar-widget"]`. Enabling any
plugin that declares a `bar-widget` kind causes Omarchy to add it to the
user's bar automatically — this is standard Omarchy behaviour for that
plugin kind, and **there is no supported flag to opt out of it**. Enabling
this plugin (step 2 above) will therefore put a small keyboard-icon indicator
in your bar showing the current mode; clicking it opens the picker. The icon
uses the bar's own foreground colour, like the clock, network, and battery
icons — it is deliberately not tinted to the lighting colour.

If you don't want it there: Omarchy's plugin enable state has no per-kind
granularity — `sam.legion-rgb` is either fully enabled (overlay picker and
bar widget together) or fully disabled, because enabling a bar-widget-kind
plugin records exactly one entry for it in `shell.json` (the bar layout
entry; confirmed in `PluginRegistry.qml: setEnabled()`), and that's also the
only record `isEnabled()` checks. There is no supported way to keep the
picker reachable from the menu while dropping just the bar indicator. The
only way to remove it is `omarchy plugin disable sam.legion-rgb`
(`omarchy plugin list` shows the id), which disables the whole plugin —
picker included; the menu row notices this itself and removes its own entry
next time it's opened (see `bin/omarchy-legion-rgb-menu-entry`). The
theme-following behaviour, hooks, and CLI are unaffected either way, because
`hooks/theme-set`, `hooks/post-boot`, and every `bin/omarchy-legion-rgb*`
invocation call the device library directly and never consult Quickshell's
enabled-plugin state — disabling the Quickshell-side plugin only removes the
picker and the bar widget, not the lighting itself.

The bar widget itself is a read-only indicator: it shows the current mode (in
its tooltip; the glyph itself is the bar's plain foreground colour, matching
the bar's other icons) and clicking it opens the picker. It has no settings
of its own — mode, effect, brightness, and override colour are all
configured through the picker or the CLI, never through the bar widget,
because the CLI is the only writer of `legion-rgb.json` (see
[Configuration](#configuration)).

### The picker

`LegionRgb.qml` offers a single searchable list, not mode-only: the three
static modes (`accent`, `layered`, `palette`) plus one row per animated
effect (see [Effect types](#effect-types)) — 14 rows in total, filterable by
typing and navigable with the arrow/page keys, mirroring the
`taxin.cursor-style` plugin's picker. Selecting a static-mode row behaves
exactly as before; selecting a named effect row sets that effect **and**
switches the mode to `effect` in one step (`omarchy-legion-rgb effect <name>
&& omarchy-legion-rgb mode effect && omarchy-legion-rgb apply`) — there is no
separate "Effect" row that applies whatever effect happens to already be
stored, since a named row now covers that case. The checkmark tracks the
effect actually selected when the stored mode is `effect`, not the `effect`
mode itself.

The row list comes from the CLI, not a copy hardcoded in the QML: `status`
(see below) now includes an `effects` array taken straight from
`spectrum.ANIMATED_EFFECTS`, so the picker can't silently drift out of sync
with what the CLI actually accepts. `audio-bounce` and `audio-ripple` are
labelled "Unverified" in the picker itself, not just in this document — see
[Effect types](#effect-types) for why.

## CLI reference

`bin/omarchy-legion-rgb` is the only thing that talks to the device. Hooks
and QML both shell out to it rather than touching `/dev/hidraw0` directly,
so everything keeps working when Quickshell isn't running — which is the
case at boot, before the shell has started.

```
omarchy-legion-rgb apply                    write the current config to the hardware
omarchy-legion-rgb status                   print resolved config, theme accent, and the animated effect list as JSON
omarchy-legion-rgb mode <name>               accent | layered | palette | effect
omarchy-legion-rgb color <#rrggbb|clear>     set or clear the manual colour override
omarchy-legion-rgb brightness <0-9|auto>     set brightness, or 'auto' to stop managing it
omarchy-legion-rgb effect <name> [speed]     set the effect used by `effect` mode (see the table below); speed 0-4
omarchy-legion-rgb install-udev [--pkexec]   install the hidraw access rule (sudo, or pkexec for a GUI prompt)
omarchy-legion-rgb setup                     idempotent first-run install: hooks, menu row, device check
```

`mode`, `color`, `brightness`, and `effect` update
`~/.config/omarchy/legion-rgb.json` and then apply immediately — there is no
separate "save" step. `status` and `apply` do not modify the config.

Exit codes: `0` success, `2` bad usage or invalid value, `3` no controller
found or `/dev/hidraw0` not writable.

Two exceptions to that list: `install-udev` propagates whatever exit code the
single privileged `sh -c` invocation returned (see `lib/udev.py: install()`;
it copies the rule, reloads udev, and triggers it in one `sudo`/`pkexec`
call, `&&`-chained so a failing step stops the rest — one password prompt
instead of three), which need not be `0`/`2`/`3` — e.g. `1` if a step fails.
And an unverified keycode reaching the point where it would be
written (`layout.UnknownKeycodeError`) is deliberately let through as an
uncaught exception, exiting `1` with a Python traceback rather than a clean
message — this is an implementation invariant violation, not a user-facing
error, and is not meant to be masked. See `lib/cli.py: main()`.

`setup` (`lib/setup.py`) has its own exit convention, documented in
[`setup` and the permission notification](#setup-and-the-permission-notification):
`0` once hooks and the menu row are installed, regardless of whether the
udev rule is still missing (that's reported and, when fixable, offered via
notification — not treated as `setup`'s own failure); non-zero only if
installing the hooks or the menu row itself failed.

## The four modes

All four modes are a single hardware effect write (`0xCB`); `effect` mode is
animated by the controller itself once written, so no mode has an ongoing
runtime cost — nothing needs to keep running after `apply` returns.

| Mode | Keyboard | Front strip |
| --- | --- | --- |
| `accent` | theme accent (or `keyboard.rgb`), solid | theme accent (or `keyboard.rgb`), solid |
| `layered` | theme accent (or `keyboard.rgb`), solid | theme `muted` colour (dim), solid — derived from the keyboard colour when the theme has no `muted` (see below) |
| `palette` | six synthesised colours banded across key regions (function/number/upper/home/lower/modifier) | theme accent (or `keyboard.rgb`), solid |
| `effect` | one of the controller's animated effects (see below), cycling a synthesised palette | same effect, same colours |

Setting `color <#rrggbb>` pins an explicit colour that replaces the theme
accent in whichever mode is active, without changing the mode itself.
`color clear` reverts to following the theme. In `effect` mode this also
replaces the multi-colour palette below with that one pinned colour — an
explicit override is a stronger signal than "look interesting," so it wins.

### `effect` mode's colour source, and where `palette` mode's colours come from

Most of the controller's animated effects are designed to cycle through
several colours and look flat given only one — that used to be `effect`
mode's whole problem: fade in, fade out, one colour. Unless `override` is
set, `effect` mode hands the controller six synthesised colours instead of
just the accent (`lib/render.py: build()`); `palette` mode uses the same six
colours, one per key region. `accent` and `layered` modes are unchanged by
this — they were already single/two-colour modes and stay that way (though
`base_color` for both now also consults `keyboard.rgb` — see below).

**Where those six colours come from (`lib/palette.py: synthesize()`).** Every
stock Omarchy theme defines a full named palette — `red`, `yellow`, `green`,
`cyan`, `blue`, `magenta` — and a theme that defines all six gets them back
completely unchanged, in that order. Many user-installed themes don't define
any of them, though — Blackgold, for instance, defines only `accent`,
`foreground`, and `background`. Looking those six names up with a shared
fallback (the old behaviour) meant every one of them silently resolved to
the same colour, so `palette` mode painted the whole keyboard one flat
colour and `effect` mode fed an "animation" six identical colours to cycle
through.

For a theme missing some or all of the named palette, `synthesize()` instead:

1. Takes whichever named colours the theme *does* define, verbatim.
2. Fills the rest from the theme's own character. `foreground` and
   `background` carry a theme's actual identity — `accent` is meant to be a
   small highlight in the source UI, not the theme itself — so those two,
   not `accent`, are the primary seeds (`lib/palette.py: _dominant_seeds()`),
   balanced against each other, with `accent`/`keyboard.rgb` capped to
   roughly one slot in six (two at most) as a highlight. This is what fixed
   Sunkissed ("mostly brown and light yellow", accent teal): it used to
   read as five-sixths teal because `accent` was seeded first and exhausted
   its own tonal ladder before anything else got a turn.
   `background` is usually too dark to use as-is — a near-black LED reads
   as an off key, not a palette colour — so it's first lifted into a
   visible lightness band, preserving its hue and saturation exactly
   (`_lift_background()`).

   How much either anchor actually *influences the fill* is continuous, not
   a switch: `_hue_trust()` ramps an anchor's trust from 0 at
   `DOMINANT_SATURATION_THRESHOLD` (reuses `MIN_SATURATION`, 0.35) up to 1
   by `HUE_TRUST_FULL_SATURATION` (0.40), and every "how much of the fill
   does this anchor get" decision is weighted by that ramp rather than an
   all-or-nothing gate. When both foreground and background qualify, the
   fill is split between them in proportion to their own trust — at full
   trust on both sides that's a true 50/50, not one seed taking the entire
   ladder (an earlier version of this mechanism got that ratio backwards:
   the weight meant "100% to the secondary seed", so any ordinarily-
   saturated background silently claimed the *whole* fill regardless of
   foreground, the same "one seed takes everything" failure this rework
   exists to eliminate, just relocated from accent to background). When
   only one of the two is present, its fill is blended with `accent`
   instead, so a theme with only `accent` + a borderline-saturation
   `foreground` doesn't flip between two structurally different algorithms
   at a single ~0.01 saturation step — it ramps in gradually either side of
   the threshold.

   `background`'s *participation* stays a hard, non-negotiable gate,
   though — below `DOMINANT_SATURATION_THRESHOLD` it contributes no hue at
   all, not even a barely-weighted one, since hue is undefined at zero
   saturation and any contribution would leak grey into the palette. This
   is what keeps Blackgold's near-black `#0D0D0D` background from ever
   injecting grey: it fails that check and is excluded outright, leaving
   its cream-gold `foreground` to carry the palette instead (with `accent`
   still just the one-slot khaki highlight). `foreground` has no such hard
   exclusion — it's always a candidate seed when present and lit, with low
   trust simply keeping its influence small. If *neither* foreground nor
   background is defined at all, this falls back to the original
   accent-led anchor list — `accent`, `foreground`, `muted`, `selection`,
   `bright_foreground`, `light_foreground`, and `keyboard.rgb` if present —
   keeping only the ones that are both visibly lit and distinguishable from
   what's already chosen, verbatim, even if two anchors differ in hue
   (they're the theme's own colours).
3. If that still isn't enough, synthesises further colours *tonally*:
   same-hue variants of the anchors already found, walking lightness across
   a fixed ladder and nudging saturation a little, via the stdlib
   `colorsys` module. Hue itself is only nudged — in small, last-resort
   steps of a few tens of degrees — when tonal variation alone can't find
   enough separation (e.g. a single very dark or very desaturated anchor
   with nothing else to draw from); in practice this triggers for well
   under 1% of realistic single-anchor themes.

A synthesised variant's saturation is never floored to a flat constant —
that would let a seed's own saturation stop mattering below the floor,
which is exactly what used to make two real, visually-identical 8-bit
colours one RGB unit apart (`(118,118,130)` S=0.0484 vs. `(118,118,131)`
S=0.0522) synthesise a pure grey ladder and a fully-saturated blue ladder
respectively. Instead, `_saturation_floor()` ramps linearly from 0 (at
S=0 — a grey anchor's variants stay grey, since hue is mathematically
undefined at zero saturation and `colorsys` returning `0.0` for it does
not mean the colour is red) up to `MIN_SATURATION` once the seed reaches
`SATURATION_RAMP_END` (0.10) — so a barely-chromatic anchor gets
barely-chromatic variants, and only a meaningfully chromatic one gets the
full floor.

Every seed — chromatic or not — draws lightness from the same single
16-rung ladder (`_LIGHTNESS_RUNGS`). An earlier version used two
differently-sized ladders, switching at `SATURATION_RAMP_END`: saturation
itself was continuous across that boundary, but the *candidate pool*
wasn't, so two seeds one RGB unit apart straddling it could still end up
choosing from entirely different rung sets — the same "manufactures an
unrelated colour from a near-identical seed" defect, just relocated from
the saturation floor to the ladder-selection boundary (measured: redmean
distance up to ~363 between corresponding output slots). A single shared
ladder has no boundary to switch across. 16 rungs is the smallest count
that reliably supplies six well-separated colours for a low-saturation
single-anchor theme, where lightness alone has to carry almost all of the
separation. A single very-low-saturation anchor with nothing else to draw
from can still legitimately run out of that one axis and cap below a very
large requested `count` (`synthesize()` returns fewer than requested
rather than manufacturing saturated colours with no connection to the
theme) — not a live concern today, since every call site asks for exactly
6, comfortably within what 16 rungs supplies.

The goal is "recognisably the theme, with visible variation", not maximum
pairwise distance — a khaki theme's keyboard should read as shades of
khaki, not a rainbow. "Distinguishable" is still a concrete check, not a
hope: a redmean colour-distance formula (`lib/palette.py: distance()`, a
cheap perceptual-difference approximation weighted by how sensitive human
vision is to each RGB channel) must be at least `MIN_DISTANCE` (60, out of
a ~0-765 range) between every pair of chosen colours, and every colour's
HLS lightness must be at least `MIN_LIGHTNESS` (0.18) so nothing reads as
an off LED. 60 is calibrated for *tonal* spacing — same-hue lightness/
saturation steps score lower on this metric than hue-rotated ones do, and
still read as clearly distinct bands on the keyboard.

For Blackgold's anchors (`accent #6E6A58`, `foreground #ebdbb2`,
`background #0D0D0D` — unusable, near-black), this produces `#EBDBB2`,
`#6E6A58`, `#D6C498`, `#EAC76D`, `#C1AE7E`, `#D3B056` — cream-gold
`foreground` leading, khaki `accent` appearing exactly once as the
highlight, and four more gold/tan shades filling out the rest, all within a
tight hue band — instead of six copies of khaki, and instead of a
hue-rotated rainbow. For Sunkissed (`accent #4a8e8f` teal,
`foreground #f0d9b5` light yellow, `background #2d2013` dark brown — usable,
lifted), this produces `#F0D9B5`, `#8F663D`, `#4A8E8F`, `#DBBF92`,
`#6C5034`, `#F0BA66` — light-yellow `foreground` and warm-brown
lifted-`background` shades splitting the majority roughly evenly, teal
`accent` appearing exactly once. (These exact bytes aren't a contract —
`test/test_palette.py`
pins the *properties* this must satisfy — dominant-family majority, one
highlight slot, six mutually distinct colours, nothing off — as the primary
check, with today's actual output kept only as a supplementary reference.)

### The LED gamut floor

Every colour above is chosen to be *recognisably the theme* — but a colour
chosen to read well on a monitor doesn't necessarily read well on an RGB
LED. A monitor shows a colour next to a dark UI background, giving the eye
something to compare it to; an LED drives all three channels hard with
nothing around it. A pale, low-chroma colour like Blackgold's `foreground`
(`#ebdbb2`, "cream") reads unambiguously warm/gold on a monitor and
washed-out pink-white on hardware — not because the palette logic is wrong
(it's arithmetically correct gold, hue and all), but because the display
gamut is completely different. Investigating a user report of `palette`
mode "making the keys pink" on Blackgold confirmed exactly this: the
synthesised palette was correct, and only the low-chroma entries looked
off, on hardware only.

`lib/render.py: _led_gamut_adjust()` corrects this once, at the actual
point of emission — the one place every mode's colours pass through on
their way to `spectrum.build_effect()` — so it applies uniformly to
`accent`, `layered`, `palette`, and `effect` alike, regardless of whether a
colour came from the theme verbatim or from `palette.synthesize()`. It
lifts a colour's *HSV* saturation (`(max−min)/max` of the channel values)
toward `LED_SATURATION_FLOOR` (0.5) while preserving hue exactly — HSV,
not the HLS saturation the rest of `lib/palette.py` uses, because the two
disagree precisely where it matters: HLS saturation is normalised against
how much room is left to black/white at a colour's own lightness, so a
very light colour's small absolute chroma reads as a *large* fraction of
that tiny remaining room (`#ebdbb2` scores 0.59 in HLS — "already
saturated"). HSV saturation instead asks how far below the brightest
channel the other two fall, which is what actually predicts an LED's
channel imbalance (`#ebdbb2` scores 0.24 there). The lift itself is a
ramp, not a flat cutoff, shaped exactly like `palette._saturation_floor()`
and reusing `palette.SATURATION_RAMP_END` as its own epsilon rather than
inventing a fourth achromatic threshold: a colour with genuinely no hue
(`#808080` and family, any grey theme) has HSV saturation 0.0, so the ramp
is 0 and it comes back byte-identical — lifting it would manufacture a hue
the theme never specified, the exact defect this codebase has fixed
repeatedly elsewhere (see `_saturation_floor()`'s history above). 0.5 was
tuned by eye against Blackgold's own five palette-mode region colours:
`home` (S 0.53) and `modifier` (S 0.59) already read as gold and must be
left alone; `function` (S 0.24), `upper` (S 0.29), and `lower` (S 0.35) all
read as washed-out and must not — 0.5 sits strictly between the two
groups.

Boosting saturation at fixed HSV *value* can quietly drag a colour's HLS
*lightness* down below `MIN_LIGHTNESS` (the same "does this read as a lit
LED" gate synthesis uses); `_led_gamut_adjust()` compensates by raising
value just enough to hold lightness at `MIN_LIGHTNESS`, never lower than
the colour's own value. A subtler, second-order problem showed up testing
this against Blackgold's actual six palette-mode colours: several
same-hue tonal variants below the floor carry part of their original
separation *in their own differing saturation* (a darker rung naturally
reaches higher chroma before clipping), which the floor — clamping every
one of them to the *same* flat value — erases, leaving lightness alone to
carry more separation than it was sized for. Measured directly:
`function` and `home` (untouched, already above the floor) landed only 14
redmean units apart post-floor despite clearing `MIN_DISTANCE` (60)
comfortably pre-floor. `lib/render.py: _adjust_and_respace()` repairs this
on the finished list of colours for a single render call (`palette` mode's
regions, `effect` mode's cycling colours): colours the floor left
untouched are never moved — "already-saturated colour is left alone" holds
absolutely — and only floor-lifted colours are nudged along a lightness
ladder (same hue, same floor-lifted saturation, nearest-to-original first)
until they clear `MIN_DISTANCE` from everything already placed.

For Blackgold's actual `palette`-mode region colours, the floor (plus the
distinctness repair it triggers for two of them) takes `#EBDBB2 → #EFD694`
(`function`), `#D6C498 → #C59C37` (`upper`), `#C1AE7E → #D0BB86`
(`lower`), while `#EAC76D` (`home`) and `#D3B056` (`modifier`) — already
past the floor — are untouched.

This is a deliberate, narrow relaxation of one previously-absolute
property: a theme defining all six named colours used to be emitted
byte-for-byte verbatim (`palette.synthesize()`'s own contract, still true
in isolation — see its docstring and
`test/test_palette.py: test_full_palette_theme_is_returned_unchanged_by_synthesis_itself`).
A pale *declared* colour washes out on an LED exactly like a pale
*synthesised* one, so past this point "unchanged" means hue unchanged, not
bytes unchanged — see
`test/test_render.py: test_palette_mode_preserves_hue_of_a_full_named_theme_even_though_bytes_change`.

**The `layered` strip, when the theme has no `muted`.** The strip used to
fall back to a hardcoded `#333333` — a colour found nowhere in the theme,
the same "invents a colour the theme never specified" defect fixed
everywhere above. Blackgold has no `muted`, so this was its actual shape:
khaki keys and a grey strip belonging to no theme. `lib/render.py:
_derive_strip_color()` instead derives a same-hue, same-saturation, darker
relative of the keyboard colour — clamped to `MIN_LIGHTNESS` so it never
reads as an off LED, and only tried if it (once both it and the keyboard
colour pass through `_led_gamut_adjust()`, the same floor they'll each
actually get at emission) still clears `MIN_DISTANCE` from the keyboard
colour; a keyboard colour too dark for "darker" to create that separation
gets a lighter strip instead, so the strip is always pushed *away* from
the keyboard colour rather than converging on it. Real theme accents are
essentially never dark enough to hit that fallback path.

### `keyboard.rgb`

A theme's directory may contain a `keyboard.rgb` file alongside
`colors.toml`: a single hex colour (e.g. `#6E6A58`), possibly with
surrounding whitespace or a trailing newline, that the theme author chose
for keyboard lighting specifically. Nothing under `/usr/share/omarchy`
currently reads this file, but it's still theme-author intent, so this
plugin honours it. It's read from the same theme directory `colors.toml` is
(v4 state path, falling back to the v3 config path — see below) via
`theme.keyboard_rgb()`.

`base_color`'s precedence is: an explicit `color <#rrggbb>` override always
wins outright; otherwise `keyboard.rgb` if the theme ships one; otherwise
the theme's `accent`; otherwise plain white if neither is available. A
missing, empty, or malformed `keyboard.rgb` degrades to "not provided"
rather than raising — a broken `keyboard.rgb` must never stop the lighting
from working (`theme.read_keyboard_rgb()`).

### Effect types

`omarchy-legion-rgb effect <name>` accepts any of:

| Effect | Speed | Direction | Clockwise | Notes |
| --- | --- | --- | --- | --- |
| `screw-rainbow` | yes | | yes | |
| `rainbow-wave` | yes | yes | | |
| `color-change` | yes | | | |
| `color-pulse` | yes | | | default |
| `color-wave` | yes | yes | | |
| `smooth` | yes | | | |
| `rain` | yes | | | |
| `ripple` | yes | | | |
| `audio-bounce` | | | | **unverified — see below** |
| `audio-ripple` | | | | **unverified — see below** |
| `type` | yes | | | reactive: lights a key as you press it, not continuously animated |

`speed` (`omarchy-legion-rgb effect <name> <0-4>`) only does anything for
the effects marked yes above; `direction` and `clockwise` are supplied
internally by `spectrum.effect_params()` with a fixed, valid value for the
effects that read them (there is no user-facing setting for either — this
change only stops an invalid `0` direction from reaching effects that
require `1`-`4`, it does not add a way to pick "up" vs. "left").
`static` (used by the three non-animated modes, not `effect` mode) is
deliberately excluded from this list.

**`audio-bounce` and `audio-ripple` are unverified.** The controller
advertises them and `spectrum.EFFECTS` already had the opcodes, so they're
exposed here rather than hidden — but they likely need an audio source
configured on the controller (see `OP_AURORA_*` / `0xA1` in
`lib/spectrum.py`, unused elsewhere in this plugin) that nothing in this
codebase sets up, and nobody has confirmed on this hardware whether they do
anything at all without one. Try them, but don't be surprised if they're
inert.

**Why `palette` uses keycode bands instead of a physical row/column map.**
The controller's key-map query (`0xC5`) was expected to return the physical
layout, but it returns a stale buffer on repeated reads — confirmed twice,
once during the initial hardware spike and again by `tools/probe-keymap.py`,
which retried with settling delays and a double-read agreement check and
still got byte-identical data for all but one row, covering only 36 of the
101 verified keycodes. That's not enough to build a reliable physical map,
so `palette` mode instead groups keycodes into six numeric bands
(`lib/layout.py: _BANDS`). Keycodes run roughly row-major on this
controller, so the bands approximate physical rows without depending on the
unreliable read.

## Theme colour source

Theme colours are read from
`~/.local/state/omarchy/current/theme/colors.toml`, the Omarchy 4 path,
falling back to `~/.config/omarchy/current/theme/colors.toml` (`theme.py:
colors_path()`).

This fallback matters on a machine upgraded from an older Omarchy: Omarchy 4
moved theme state to `~/.local/state/omarchy/`, but the old
`~/.config/omarchy/current/theme/` directory can still exist, populated with
generated per-app config files and **no `colors.toml`**. A hook or script
written against only the documented v4 path finds nothing there and would
fail silently on such a machine. The v4-then-v3 path order was confirmed by
reading `currentThemePath` in `/usr/share/omarchy/shell/Commons/Color.qml`.

Relevant keys read from `colors.toml`: `accent` (used by `accent`/`layered`/
`palette` modes as the base colour, and also as a synthesis highlight) and
`muted` (used by `layered` mode for the strip, and also as a synthesis
anchor), plus the named palette (`red`, `yellow`, `green`, `cyan`, `blue`,
`magenta`) and `foreground`/`background` (the primary synthesis seeds) and
the remaining fallback anchor colours (`selection`, `bright_foreground`,
`light_foreground`) used to synthesise `palette` and `effect` modes'
colours when the named palette is incomplete — see
[`effect` mode's colour source, and where `palette` mode's colours come
from](#effect-modes-colour-source-and-where-palette-modes-colours-come-from)
above. A theme missing a key falls back to a sane default rather than
erroring — see `theme.rgb()`. `keyboard.rgb`, a sibling file rather than a
`colors.toml` key, is documented in [`keyboard.rgb`](#keyboardrgb) above.

## Configuration

`~/.config/omarchy/legion-rgb.json`. `bin/omarchy-legion-rgb` (via
`lib/config.py: update()`/`save()`) is the only writer. The QML picker never
touches the file directly — every state change it makes shells out to the
CLI (e.g. `omarchy-legion-rgb mode <x> && omarchy-legion-rgb apply`), the
same single-writer discipline used for the hardware itself, so the config
can't drift out of sync with whatever the CLI would produce:

```json
{
  "enabled": true,
  "followTheme": true,
  "mode": "accent",
  "effect": "color-pulse",
  "speed": 2,
  "brightness": null,
  "override": null,
  "profile": 7
}
```

Stored outside `shell.json` deliberately: the post-boot hook must be able to
read it before the Quickshell process exists.

**`brightness: null` means "not managed."** The plugin never touches the
hardware's brightness level unless you explicitly set one — `apply` (and
therefore every theme change, boot, and mode switch) leaves whatever
brightness the keyboard already has alone. Run `omarchy-legion-rgb
brightness <0-9>` to take over and pin a level; run `omarchy-legion-rgb
brightness auto` to hand control back to the hardware (sets it back to
`null`). `status`'s JSON reflects this directly — `"brightness": null` means
unmanaged, a number means that level is asserted on every apply.

## Lifecycle

| Trigger | Hook | Action |
| --- | --- | --- |
| Theme change | `~/.config/omarchy/hooks/theme-set.d/50-legion-rgb.sh` | re-applies the current mode with the new theme colours, only if `followTheme` is true |
| Desktop start | `~/.config/omarchy/hooks/post-boot.d/50-legion-rgb.sh` | re-asserts slot 7 and effect; brightness only if a level is configured |
| First plugin load | `LegionRgb.qml`, once (marker-gated) | runs `omarchy-legion-rgb setup`: installs the two hooks above, the menu row, and checks/notifies about device permission |

Both hooks are written to never abort the hook chain: `apply`'s stdout and
stderr are discarded and its exit code is ignored (`|| true`), and each hook
exits `0` even if the plugin directory doesn't exist or `apply` fails,
because lighting is cosmetic and must never block a theme change or a boot.

**`followTheme: false` does not pin the current colour.** It only gates the
`theme-set` hook, so an *immediate* re-paint on `omarchy theme set` is
skipped. `post-boot` does not check `followTheme` at all — it unconditionally
calls `apply`, which re-reads `colors.toml` and repaints in whatever the
*current* accent is, on every boot. So with `followTheme: false` and no
`override` set, the keyboard still drifts to match the theme, just one boot
(or manual `apply`) later than with `followTheme: true`. The only way to
truly pin a colour that survives both theme changes and reboots is
`omarchy-legion-rgb color <#rrggbb>`, which sets `override` — `base_color()`
in `lib/render.py` prefers `override` over the theme accent unconditionally,
regardless of `followTheme`.

Resume-from-suspend is not handled by a dedicated hook. The controller is
expected to retain its state across suspend, the same way it does across
Quickshell restarts — this is unverified on real hardware; see
`test/hardware-checklist.md`. If lighting is lost after resume, add a
systemd sleep hook that calls `omarchy-legion-rgb apply`.

## Troubleshooting

### `/dev/hidraw0 is not writable` (exit code 3)

This means the udev rule either isn't installed or hasn't applied yet.

1. Confirm the controller is present:
   ```bash
   lsusb | grep 048d:c988
   ```
   If nothing prints, this isn't the right machine for this plugin —
   `layout.py` is specific to the 16IRX8's verified keycodes and refusing to
   guess on other hardware is deliberate.

2. Install the rule and reload udev:
   ```bash
   ./bin/omarchy-legion-rgb install-udev
   ```
   This runs `install`, `udevadm control --reload-rules`, and `udevadm
   trigger -s hidraw` as one `&&`-chained `sudo sh -c '...'` invocation, so
   it prompts for a password once, not once per step. If the plugin already
   ran its first-load `setup` and found the device present but not writable,
   it will have sent a desktop notification instead — clicking it does the
   same thing via `install-udev --pkexec`, prompting graphically once rather
   than needing a terminal.

3. Check the device permissions directly:
   ```bash
   ls -l /dev/hidraw0
   ```
   It should read `crw-rw---- root input`. If the group is something other
   than `input`, or the rule file is missing from
   `/etc/udev/rules.d/99-legion-spectrum.rules`, re-run `install-udev`.

4. Confirm your user is in the `input` group (`groups`) and that you've
   logged in since being added to it — group membership from `usermod` only
   takes effect on the next login session.

5. If the rule is installed and the permissions look right but the command
   still fails, unplug/replug is not applicable (the controller is internal)
   — try `sudo udevadm trigger -s hidraw` again, or as a last resort reboot
   so the rule is applied from a cold device state.

### No `/dev/hidraw*` node matches at all

`find_device_path()` in `lib/spectrum.py` looks for a hidraw node whose
`uevent` mentions vendor `048D` and product `C988`, then double-checks its
report descriptor for the vendor usage page. If no node matches, the
keyboard controller either isn't this chip or the kernel `hid` driver hasn't
bound to it — check `dmesg | grep -i hid` for anything relevant after boot.

### `no colors.toml at ...` (exit code 2)

Neither theme path exists yet. This is normal immediately after a fresh
Omarchy install before any theme has been set — run `omarchy theme set
<name>` once to populate
`~/.local/state/omarchy/current/theme/colors.toml`, then retry. If a theme
has been set and this still happens, check whether only the old
`~/.config/omarchy/current/theme/` directory exists and is missing
`colors.toml` — see [Theme colour source](#theme-colour-source).

## Repository layout

```
manifest.json              plugin manifest — declares the overlay and bar-widget entry points
LegionRgb.qml               picker overlay: static modes + named animated effects (brightness, override colour are CLI-only)
LegionRgbWidget.qml          bar indicator: shows current mode in its tooltip, opens the picker
bin/                         CLI and installer scripts; only bin/omarchy-legion-rgb touches the device
lib/                          spectrum.py (protocol/device I/O), layout.py (verified keycodes),
                              theme.py (colors.toml, keyboard.rgb), palette.py (N-colour synthesis),
                              render.py (config+theme -> effect bytes),
                              config.py, cli.py, udev.py, setup.py (first-run install),
                              notify.py (permission-fix notification)
hooks/theme-set               re-applies lighting on theme change
hooks/post-boot                re-applies lighting on desktop start
udev/99-legion-spectrum.rules  hidraw access rule, installed by install-udev
tools/probe-keymap.py         the probe that established the 0xC5 stale-buffer behaviour
test/                          pytest suite (device I/O behind a seam, no hardware needed) plus
                                test_hooks.sh and hardware-checklist.md
```

## Testing

```bash
./venv/bin/python -m pytest    # unit tests — no hardware required
./test/test_hooks.sh           # hook installer and never-abort behaviour
```

Device I/O sits behind a seam (`spectrum.HidIo` vs. an injectable backend),
so the suite runs without the controller attached. What can't be unit
tested — does a mode actually look right on the physical keyboard, does the
front strip pick up `muted` correctly, does Fn+Space still cycle the user's
own slots — is `test/hardware-checklist.md`, a short manual checklist run
against real hardware.

## Non-goals

- Lid logo control — there is no logo LED on this model.
- Screen-mirroring effects (Aurora bitmap streaming, opcode `0xA1`). The
  opcode is defined in `lib/spectrum.py` but unused; supporting it would
  require a daemon, which this design deliberately avoids. (This is
  unrelated to the `audio-bounce`/`audio-ripple` *effect types* selectable
  via `effect` mode — those go through the ordinary `0xCB` effect write, not
  Aurora, but are unverified for a different reason; see
  [Effect types](#effect-types).)
- Other Legion models. The keycode tables in `lib/layout.py` are specific to
  the 16IRX8, and `find_device_path()` in `lib/spectrum.py` only matches
  this exact vendor/product ID (`048d:c988`), so it fails closed
  (`DeviceNotFound`) on unfamiliar hardware rather than guessing.
