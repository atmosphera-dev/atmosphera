#!/usr/bin/env bash
# Use the built unit's PATH. The desktop's PATH must not satisfy this check.
set -euo pipefail
out=$1
for unit in atmosphera-fcitx5.service xremap-atmosphera.service; do
  bin_path=$(sed -n 's/^Environment=PATH=//p' "$out/etc/systemd/user/$unit")
  commands=(busctl systemctl hyprctl)
  # The macOS maps run `niri msg`.
  [[ $unit != xremap-atmosphera.service ]] || commands+=(niri)
  for cli in "${commands[@]}"; do
    executable=$(PATH="$bin_path" command -v "$cli")
    [[ $executable == /nix/store/*/bin/"$cli" && -x $executable ]]
    printf '%s: %s\n' "$unit" "$executable"
  done
done
