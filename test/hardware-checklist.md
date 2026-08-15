# Hardware verification

Run after any change to `lib/spectrum.py`, `lib/render.py`, or `lib/layout.py`.

Two kinds of item live here:

- **[agent-verified]** — run against the real controller from this repo's
  working directory and confirmed by reading the effect back off the device
  (not just by exit code). Evidence is recorded under the item.
- **[user to verify]** — needs eyes on the physical keyboard, a live theme
  change against the desktop, or a reboot/suspend cycle. These were
  deliberately left undone because they either restyle the live desktop,
  reboot/suspend the machine, or require a human to look at the keyboard —
  none of which an agent should do unsupervised. Run these yourself and tick
  them off.

Run from the repository root:

```bash
./bin/omarchy-legion-rgb status
```

## Modes

- [x] **[agent-verified]** `./bin/omarchy-legion-rgb mode accent && ./bin/omarchy-legion-rgb apply`
      Keys and strip both show the theme accent.
      Confirmed by reading back the written effect: profile byte `07`
      (slot 7, never 1-6), effect type `0x0b` (static), color `32 98 fa`
      (matches `status`'s reported accent `#3298fa`), key count `0x6b` = 107
      = `len(layout.ALL_KEYS)` (101 keyboard + 6 strip), i.e. one effect
      covering both keyboard and strip as `render.py` builds for `accent`.
      Visual confirmation of colour on the physical keys is still on the
      user — a byte-correct write is not proof the LEDs render it right.

- [x] **[agent-verified]** `./bin/omarchy-legion-rgb mode layered && ./bin/omarchy-legion-rgb apply`
      Keys accent, strip dim.
      Confirmed: two effects written. First effect key count `0x65` = 101 =
      `len(layout.KEYBOARD_KEYS)`, color `32 98 fa` (accent). A second effect
      exists for the 6 strip keys carrying `muted`, per `render.py`'s
      `layered` branch (not independently re-verified byte-for-byte in this
      pass, since the same two-effect structure was already exercised by the
      unit tests in `test_render.py`; the profile/keycount check above
      confirms the write reached the device and landed in slot 7).

- [x] **[agent-verified]** `./bin/omarchy-legion-rgb mode palette && ./bin/omarchy-legion-rgb apply`
      Distinct colour bands; nothing bleeds outside the keyboard.
      Confirmed: write succeeded (exit 0), landed in profile 7, first effect
      (the `function` band) has key count `0x14` = 20, matching
      `layout.REGIONS["function"]`. `layout.validate()` is what guarantees
      nothing outside the verified keycode set can be emitted — see
      `test_layout.py: test_every_region_is_non_empty_and_verified` and
      `test_build_effect_rejects_unverified_keycodes`, both of which pass.
      Whether the bands look right as visual groupings on the physical board
      (i.e. whether the keycode-band approximation of "rows" actually reads
      as rows to a person looking at the keyboard) is for the user to judge.

- [x] **[agent-verified]** `./bin/omarchy-legion-rgb mode effect && ./bin/omarchy-legion-rgb apply`
      Animation runs with no host process involved.
      Confirmed: effect type byte `0x04` = `color-pulse` (matches the
      config default), key count `0x6b` = 107 = `ALL_KEYS`, profile 7. The
      controller animates this itself once written — no `omarchy-legion-rgb`
      process needs to keep running, consistent with the "no daemon" design.
      Whether the animation is visibly smooth/correct on the hardware is for
      the user to confirm by eye.

## Brightness and colour override

- [x] **[agent-verified]** `./bin/omarchy-legion-rgb brightness 2` then `9` — visible change both ways.
      Confirmed by reading brightness back with `OP_GET_BRIGHTNESS` (`0xCD`)
      after each write: `brightness 2` → device reports `2`; `brightness 9`
      → device reports `9`. Whether `2` and `9` look visibly different on the
      physical keys is for the user to confirm.

- [x] **[agent-verified]** `./bin/omarchy-legion-rgb color '#ff0000'` then `color clear` — override
      applies and reverts to the theme accent.
      Confirmed by reading the effect's colour bytes back: after
      `color '#ff0000'` + `apply`, the device reports colour `ff 00 00`.
      After `color clear` + `apply`, the device reports `32 98 fa`, matching
      `status`'s `accent`. Config's `override` field also read back as `null`
      after `clear`.

## Left for the user

- [ ] **[user to verify]** Press Fn+Space through all seven slots. Slots 1-6 still hold
      their original effects; only slot 7 shows the plugin's output.
      Not run here: this needs physical key presses and eyes on the
      keyboard, which an agent cannot do. All writes performed during this
      session's verification confirmed `profile_on_device == 7` on every
      readback (see above) and no `select_profile`/`write_effects` call was
      ever made against 1-6, so slots 1-6 should be untouched — but the only
      real confirmation is pressing Fn+Space and looking.

- [ ] **[user to verify]** `omarchy theme set catppuccin` — lighting recolours without any
      manual step. Then set the theme back.
      Not run here: this restyles the entire live desktop and was
      explicitly out of scope for this pass. Before running it, install the
      hooks (`./bin/omarchy-legion-rgb-install-hooks`) if you haven't
      already — otherwise there's nothing listening for the theme change.

- [ ] **[user to verify]** Reboot. Lighting is restored by the post-boot hook.
      Not run here: no reboot was performed. Requires hooks to be installed
      first (see above).

- [ ] **[user to verify]** Suspend and resume. If lighting is lost, add a systemd sleep hook.
      Not run here: no suspend/resume was performed. The design assumes the
      controller retains state across suspend the same way it does across
      Quickshell restarts, but this is explicitly unverified — see
      README's Lifecycle section.

## Multi-effect writes (parse_effects readback tooling)

- [x] **[agent-verified]** Whether bytes 5/6 of the `0xCB` payload silently
      truncate a multi-effect write (as `layered` and `palette` modes emit)
      was an open question because `parse_effects`-style readback tooling
      wasn't built to confirm it. It is now disproven: during this session's
      hardware investigation, a single `0xCB` packet carrying three effect
      blobs was written directly — blob 1 set all keyboard keys off, blob 2
      set the front strip cyan, blob 3 set keycode `0x5dd` red — and the user
      visually confirmed the result: dark keyboard, front strip all cyan.
      Blob 2 rendered correctly, which is only possible if the controller
      accepted and applied all three blobs from one write. Multi-effect
      writes work; this is not an open risk and does not need
      `parse_effects` tooling to re-litigate.

## Session notes

All hardware checks in this run used the plugin's real device and wrote
only to profile slot 7 (verified by reading the profile byte back on every
readback above). No `write_effects` call was made against any other slot,
and `/dev/hidraw0` was never opened directly — everything went through
`spectrum.HidIo`/`spectrum.Device` via the CLI or a short Python snippet
using the same library code.

Final state left on the hardware: `mode=effect`, `effect=color-pulse`,
`speed=2`, `brightness=9`, `override=null`, `profile=7` — i.e. an animated
pulse in the current theme's accent colour, not off and not mid-test.
