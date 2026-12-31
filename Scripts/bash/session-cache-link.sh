#!/usr/bin/env bash
# Qt syncs its pipeline file while the shell waits for a window to close.
# Keep that file in session memory without passing a cache override to apps.
set -euo pipefail

runtime_is_private_tmpfs() {
    [[ -n ${XDG_RUNTIME_DIR:-} && -d $XDG_RUNTIME_DIR && -O $XDG_RUNTIME_DIR ]] &&
        [[ $(stat -f -c %T -- "$XDG_RUNTIME_DIR") == tmpfs ]]
}

pipeline_name() {
    local cpu
    cpu=$(uname -m)
    case "$cpu" in
        x86_64) ;;
        aarch64) cpu=arm64 ;;
        *) return 1 ;;
    esac
    printf 'qtpipelinecache-%s-little_endian-lp64\n' "$cpu"
}

prepare_target() {
    local target=$1
    if [[ ! -e $target && ! -L $target ]]; then
        mkdir -m 0700 -- "$target" || [[ -d $target && ! -L $target && -O $target ]]
    fi
    [[ -d $target && ! -L $target && -O $target ]] || return 1
    chmod 0700 -- "$target"
}

is_our_link() {
    [[ -L $1 && $(readlink -- "$1") == "$2" ]]
}

prepare_link() {
    local link=$1 target=$2
    mkdir -p -- "${link%/*}"
    if is_our_link "$link" "$target"; then
        return 0
    elif [[ -L $link ]]; then
        [[ ! -e $link ]] || return 0
        rm -- "$link"
    elif [[ -d $link ]]; then
        find "$link" -maxdepth 1 -type f -name 'qqpc_*' -delete
        rmdir -- "$link" || {
            is_our_link "$link" "$target" && return 0
            return 1
        }
    elif [[ -e $link ]]; then
        return 1
    fi
    ln -sT -- "$target" "$link" || is_our_link "$link" "$target"
}

main() {
    local name target cache
    runtime_is_private_tmpfs || return 0
    name=$(pipeline_name) || return 0
    target=$XDG_RUNTIME_DIR/atmosphera-$name
    prepare_target "$target" || return 1
    cache=${XDG_CACHE_HOME:-}
    [[ $cache == /* ]] || cache=$HOME/.cache
    prepare_link "$cache/quickshell/$name" "$target"
}

main
