#!/usr/bin/env bash
# Compile the shell's fragment shaders.
#
# Usage: shaders-compile.sh [NAME.frag...]   (default: every one in Shaders/frag)
#
# Nothing in Shaders/qsb is replaced unless every requested shader compiled.
# QSB_BIN names another qsb executable.
set -euo pipefail

SHADERS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/Shaders"
SOURCE_DIR="$SHADERS_ROOT/frag"
DEST_DIR="$SHADERS_ROOT/qsb"
STAGE=""

fail() { echo "Error: $*" >&2; exit 1; }

find_compiler() {
    local path
    for path in ${QSB_BIN:+"$QSB_BIN"} /usr/lib/qt6/bin/qsb /usr/lib64/qt6/bin/qsb; do
        if [ -f "$path" ] && [ -x "$path" ]; then
            printf '%s\n' "$path"
            return
        fi
        # An explicit choice is never replaced by another compiler.
        if [ -n "${QSB_BIN:-}" ]; then break; fi
    done
    return 1
}

# Sets SHADERS to the requested names, each once, or to all of them.
select_shaders() {
    local name path
    local -A seen=()
    SHADERS=()
    if [ $# -eq 0 ]; then
        shopt -s dotglob
        for path in "$SOURCE_DIR"/*.frag; do
            if [ -e "$path" ]; then set -- "$@" "${path##*/}"; fi
        done
        [ $# -gt 0 ] || fail "no shaders in $SOURCE_DIR."
    fi
    for name in "$@"; do
        path="$SOURCE_DIR/$name"
        if [[ "$name" == */* || "$name" != *.frag || ! -f "$path" || ! -r "$path" ]]; then
            fail "'$name' is not a readable .frag file in $SOURCE_DIR. Nothing was compiled."
        fi
        if [ -z "${seen["$name"]:-}" ]; then
            seen["$name"]=1
            SHADERS+=("$name")
        fi
    done
}

# Compiles every shader into the stage, also after a failure, so one run shows all errors.
compile_shaders() {
    local compiler="$1" name failed=0
    for name in "${SHADERS[@]}"; do
        if ! "$compiler" --qt6 -o "$STAGE/$name.qsb" "$SOURCE_DIR/$name"; then
            echo "Error: $name did not compile." >&2
            failed=$((failed + 1))
        elif [ ! -s "$STAGE/$name.qsb" ]; then
            echo "Error: qsb reported success for $name but wrote no output." >&2
            failed=$((failed + 1))
        fi
    done
    [ "$failed" -eq 0 ] || fail "$failed of ${#SHADERS[@]} shader(s) failed. $DEST_DIR is unchanged."
}

publish_shaders() {
    local name published=0
    for name in "${SHADERS[@]}"; do
        # -T: a directory in the way is an error, not a place to put the file.
        mv -fT -- "$STAGE/$name.qsb" "$DEST_DIR/$name.qsb" \
            || fail "could not replace $DEST_DIR/$name.qsb. $published of ${#SHADERS[@]} shader(s) were replaced before it."
        published=$((published + 1))
        echo "Compiled $name to Shaders/qsb/$name.qsb"
    done
}

remove_stage() { if [ -n "$STAGE" ]; then rm -rf -- "$STAGE"; fi; }

main() {
    local compiler
    compiler="$(find_compiler)" || fail "qsb binary not found${QSB_BIN:+ at $QSB_BIN}. Install Qt 6's shader tools or set QSB_BIN."
    select_shaders "$@"
    mkdir -p -- "$DEST_DIR"
    trap remove_stage EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    # Next to the outputs, so that each one is replaced by a rename.
    STAGE="$(mktemp -d -- "$DEST_DIR/.compile.XXXXXXXX")"
    compile_shaders "$compiler"
    publish_shaders
    echo "Shader compilation complete: ${#SHADERS[@]} shader(s)."
}

main "$@"
