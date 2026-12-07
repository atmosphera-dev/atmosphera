#!/usr/bin/env bash
# Run inside the assigned VM with TMPDIR on its project disk.
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")/../.." && pwd)
: "${TMPDIR:?Use the disk-backed workspace of the assigned VM}"
work=$(mktemp -d "$TMPDIR/async-lease.XXXXXX")
trap 'rm -r -- "$work"' EXIT
mkdir -m 700 "$work/Helpers"
cp "$root/Helpers/AsyncLease.js" "$work/Helpers/"
# Quickshell resolves the imports relative to its config root.
sed 's|"../../../Helpers/AsyncLease.js"|"Helpers/AsyncLease.js"|' \
  "$root/Scripts/dev/fixtures/AsyncLeaseUnits.qml" > "$work/shell.qml"
: "${XDG_RUNTIME_DIR:?Use the assigned guest session runtime directory}"
QT_QPA_PLATFORM=offscreen timeout 20 qs -p "$work/shell.qml"
