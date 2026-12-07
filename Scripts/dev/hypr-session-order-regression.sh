#!/usr/bin/env bash
# Run in the test guest with a real user manager and disk-backed TMPDIR.
set -euo pipefail
units=$(realpath "$(dirname "${BASH_SOURCE[0]}")/../systemd")
fixture=$(mktemp -d "${TMPDIR:?}/hypr-order.XXXXXXXX")
source_target=${1:-/usr/lib/systemd/user/hyprland-session.target}
prefix=${fixture##*.}
hypr="atmosphera-test-$prefix-hypr.target"
graphical="atmosphera-test-$prefix-graphical.target"
shell="atmosphera-test-$prefix-shell.service"
lifetime="atmosphera-test-$prefix-lifetime.service"
names=("$hypr" "$graphical" "$shell" "$lifetime")

cleanup() {
  systemctl --user stop "${names[@]}"
  for unit in "${names[@]}"; do
    local link="$XDG_RUNTIME_DIR/systemd/user/$unit"
    if [[ -L $link && $(readlink "$link") == "$fixture/$unit" ]]; then rm -- "$link"; fi
    rm -- "$fixture/$unit"
  done
  systemctl --user daemon-reload
  rmdir -- "$fixture"
}

unit_edges() {
  sed -n -e '/^\[Service\]/q' -e '/^\(Before\|After\|BindsTo\|Requires\|Requisite\|PartOf\|PropagatesStopTo\)=/p' "$1" |
    sed -e "s/graphical-session\.target/$graphical/g" -e "s/atmosphera\.service/$shell/g" \
        -e "s/hyprland-session\.target/$hypr/g"
}

state() {
  systemctl --user show --property=ActiveState --value "$1"
}

assert_state() {
  local actual
  actual=$(state "$1")
  if [[ $actual != "$2" ]]; then
    printf '%s: expected %s, got %s\n' "$1" "$2" "$actual" >&2
    return 1
  fi
}

trap cleanup EXIT
printf '[Unit]\nDescription=Fixture graphical target\n' > "$fixture/$graphical"
{
  printf '[Unit]\nDescription=Fixture Hyprland target\nWants=%s\n' "$shell"
  unit_edges "$source_target"
} > "$fixture/$hypr"
{
  printf '[Unit]\nDescription=Fixture shell\n'
  unit_edges "$units/atmosphera.service"
  # Hold readiness until the assertion; substitute notify for the real D-Bus name.
  printf '[Service]\nType=notify\nExecStart=/usr/bin/sleep infinity\n'
} > "$fixture/$shell"
{
  printf '[Unit]\nDescription=Fixture helper lifetime\n'
  unit_edges "$units/atmosphera-session-helpers.service"
  printf '[Service]\nType=oneshot\nRemainAfterExit=yes\nExecStart=/usr/bin/true\n'
} > "$fixture/$lifetime"

for unit in "${names[@]}"; do systemctl --user link --runtime "$fixture/$unit"; done
systemctl --user start --job-mode=fail --no-block "$hypr"
for ((i=0; i<50; i++)); do
  if [[ $(state "$shell") == activating ]]; then break; fi
  sleep .1
done
systemctl --user show --property=Id,ActiveState,After,Job "${names[@]}"
assert_state "$shell" activating
assert_state "$graphical" active
assert_state "$hypr" active
timeout 10s systemctl --user start --job-mode=fail "$lifetime"
assert_state "$lifetime" active
assert_state "$shell" activating
systemctl --user stop "$hypr"
assert_state "$graphical" inactive
assert_state "$lifetime" inactive
printf 'PASS (%s): target and helpers did not wait for shell readiness; target teardown stopped graphical session and helpers\n' "$source_target"
