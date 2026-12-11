#!/usr/bin/env bash
# Run from the natural session of an owned test VM. Drive the visible panel,
# not wallpaper IPC, between recording the baseline and checking the result.
set -euo pipefail

wallpaper() {
    qs -c atmosphera ipc call wallpaper get "$screen"
}

screen=$(niri msg --json outputs | jq -er '[to_entries[] | select(.value.logical != null)] | select(length == 1) | .[0].key')
case ${1:-} in
    before)
        [[ $# == 1 ]]
        wallpaper
        ;;
    applied)
        [[ $# == 3 && $2 != "$3" && -f $2 ]]
        expected=$2 previous=$3
        for ((i=0; i<24; i++)); do
            actual=$(wallpaper)
            if [[ $actual == "$expected" ]]; then
                printf 'PASS: %s changed from %q to %q\n' "$screen" "$previous" "$actual"
                exit 0
            fi
            sleep 0.25
        done
        printf 'FAIL: %s stayed at %q (before %q; wanted %q)\n' "$screen" "$actual" "$previous" "$expected" >&2
        exit 1
        ;;
    *) printf 'Usage: %s before | applied EXPECTED PREVIOUS\n' "$0" >&2; exit 2;;
esac
