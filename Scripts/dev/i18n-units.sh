#!/usr/bin/env bash
# Run inside the assigned VM with TMPDIR on its project disk.
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")/../.." && pwd)
: "${TMPDIR:?Use the disk-backed workspace of the assigned VM}"
work=$(mktemp -d "$TMPDIR/i18n.XXXXXX")
trap 'rm -r -- "$work"' EXIT
mkdir -m 700 "$work/Helpers"
cp "$root/Helpers/I18nState.js" "$root/Helpers/TranslationInterpolation.js" "$root/Helpers/WallpaperModelLabels.js" "$work/Helpers/"
sed 's|../../../Helpers/|Helpers/|g' "$root/Scripts/dev/fixtures/i18n-units.qml" > "$work/shell.qml"
: "${XDG_RUNTIME_DIR:?Use the assigned guest session runtime directory}"
QT_QPA_PLATFORM=offscreen timeout 20 qs -p "$work/shell.qml"
