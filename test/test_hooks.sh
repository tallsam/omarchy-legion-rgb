#!/usr/bin/env bash
# Verifies the hook scripts are self-locating, executable, and idempotent.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
fail() { echo "FAIL: $1" >&2; exit 1; }

[[ -x "$ROOT/hooks/theme-set" ]] || fail "hooks/theme-set is not executable"
[[ -x "$ROOT/hooks/post-boot" ]] || fail "hooks/post-boot is not executable"
[[ -x "$ROOT/bin/omarchy-legion-rgb-install-hooks" ]] || fail "installer is not executable"

bash -n "$ROOT/hooks/theme-set" || fail "theme-set has a syntax error"
bash -n "$ROOT/hooks/post-boot" || fail "post-boot has a syntax error"

# A hook must never abort the whole hook chain when the device is absent.
grep -q '|| true' "$ROOT/hooks/theme-set" || fail "theme-set must not fail the hook chain"
grep -q '|| true' "$ROOT/hooks/post-boot" || fail "post-boot must not fail the hook chain"

# Installing twice must leave exactly one copy.
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
HOME="$TMP" "$ROOT/bin/omarchy-legion-rgb-install-hooks" >/dev/null
HOME="$TMP" "$ROOT/bin/omarchy-legion-rgb-install-hooks" >/dev/null
count=$(find "$TMP/.config/omarchy/hooks/theme-set.d" -name '*legion-rgb*' | wc -l)
[[ "$count" == "1" ]] || fail "expected 1 installed theme hook, found $count"

echo "PASS"
