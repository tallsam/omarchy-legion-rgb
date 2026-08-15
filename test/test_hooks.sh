#!/usr/bin/env bash
# Verifies the hook scripts are self-locating, executable, and idempotent.
# Also verifies the never-abort guarantee under real failure modes.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
fail() { echo "FAIL: $1" >&2; exit 1; }

# All temp dirs created below are tracked here and cleaned up together, since
# TMP is reassigned per test block and a per-block trap would only ever catch
# the last one.
TMP_DIRS=()
cleanup() { for d in "${TMP_DIRS[@]}"; do rm -rf "$d"; done; }
trap cleanup EXIT
new_tmp() { TMP="$(mktemp -d)"; TMP_DIRS+=("$TMP"); }

[[ -x "$ROOT/hooks/theme-set" ]] || fail "hooks/theme-set is not executable"
[[ -x "$ROOT/hooks/post-boot" ]] || fail "hooks/post-boot is not executable"
[[ -x "$ROOT/bin/omarchy-legion-rgb-install-hooks" ]] || fail "installer is not executable"

bash -n "$ROOT/hooks/theme-set" || fail "theme-set has a syntax error"
bash -n "$ROOT/hooks/post-boot" || fail "post-boot has a syntax error"

# A hook must never abort the whole hook chain when the device is absent.
grep -q '|| true' "$ROOT/hooks/theme-set" || fail "theme-set must not fail the hook chain"
grep -q '|| true' "$ROOT/hooks/post-boot" || fail "post-boot must not fail the hook chain"

# Installing twice must leave exactly one copy in each hook directory.
new_tmp
HOME="$TMP" "$ROOT/bin/omarchy-legion-rgb-install-hooks" >/dev/null
HOME="$TMP" "$ROOT/bin/omarchy-legion-rgb-install-hooks" >/dev/null
count_theme=$(find "$TMP/.config/omarchy/hooks/theme-set.d" -name '*legion-rgb*' | wc -l)
count_boot=$(find "$TMP/.config/omarchy/hooks/post-boot.d" -name '*legion-rgb*' | wc -l)
[[ "$count_theme" == "1" ]] || fail "expected 1 installed theme hook, found $count_theme"
[[ "$count_boot" == "1" ]] || fail "expected 1 installed boot hook, found $count_boot"

# Behavioral test: post-boot must exit 0 even when apply fails.
new_tmp
mkdir -p "$TMP/.config/omarchy/plugins/sam.legion-rgb/bin"
cat > "$TMP/.config/omarchy/plugins/sam.legion-rgb/bin/omarchy-legion-rgb" <<'EOF'
#!/bin/bash
if [[ "$1" == "apply" ]]; then
  exit 7
fi
exit 0
EOF
chmod +x "$TMP/.config/omarchy/plugins/sam.legion-rgb/bin/omarchy-legion-rgb"
HOME="$TMP" bash "$ROOT/hooks/post-boot" || fail "post-boot did not exit 0 when apply failed"

# Behavioral test: theme-set must exit 0 even when status fails.
new_tmp
mkdir -p "$TMP/.config/omarchy/plugins/sam.legion-rgb/bin"
cat > "$TMP/.config/omarchy/plugins/sam.legion-rgb/bin/omarchy-legion-rgb" <<'EOF'
#!/bin/bash
if [[ "$1" == "status" ]]; then
  exit 3
fi
exit 0
EOF
chmod +x "$TMP/.config/omarchy/plugins/sam.legion-rgb/bin/omarchy-legion-rgb"
HOME="$TMP" bash "$ROOT/hooks/theme-set" || fail "theme-set did not exit 0 when status failed"

# Behavioral test: theme-set must not call apply when followTheme is false.
new_tmp
CANARY="$TMP/canary"
mkdir -p "$TMP/.config/omarchy/plugins/sam.legion-rgb/bin"
cat > "$TMP/.config/omarchy/plugins/sam.legion-rgb/bin/omarchy-legion-rgb" <<EOF
#!/bin/bash
if [[ "\$1" == "status" ]]; then
  echo '{"followTheme": false}'
  exit 0
fi
if [[ "\$1" == "apply" ]]; then
  touch "$CANARY"
  exit 0
fi
exit 0
EOF
chmod +x "$TMP/.config/omarchy/plugins/sam.legion-rgb/bin/omarchy-legion-rgb"
HOME="$TMP" bash "$ROOT/hooks/theme-set"
[[ ! -f "$CANARY" ]] || fail "theme-set called apply when followTheme was false"

# Behavioral test: both hooks must exit 0 when plugin directory does not exist.
new_tmp
HOME="$TMP" bash "$ROOT/hooks/post-boot" || fail "post-boot did not exit 0 when plugin dir absent"
HOME="$TMP" bash "$ROOT/hooks/theme-set" || fail "theme-set did not exit 0 when plugin dir absent"

echo "PASS"
