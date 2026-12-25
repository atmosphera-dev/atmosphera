# shellcheck shell=bash
# Identity of the development image: everything its build can read.
# Sourced by container-run.sh. Uses only bash and sha256sum, plus readlink for a link.

# NUL-framed records for every entry below a build context, in a fixed order.
# A copied file, its name and its executable bit reach the image, so all count.
# Files the Dockerfile doesn't copy count too: a rebuild from cached layers is
# cheap, and a second list of inputs would go stale like the first one did.
context_inventory() {
    local context="$1" prefix="${2:-}" path name detail mode
    local LC_ALL=C
    if ! [[ -d "$context" && -r "$context" && -x "$context" ]]; then
        echo "image identity: cannot read directory '$context'" >&2
        return 1
    fi
    for path in "$context"/*; do
        name="$prefix${path##*/}"
        if [ -L "$path" ]; then
            detail="$(readlink -- "$path")" || return 1
            printf 'link\0%s\0%s\0' "$name" "$detail"
        elif [ -d "$path" ]; then
            printf 'directory\0%s\0' "$name"
            context_inventory "$path" "$name/" || return 1
        elif [ -f "$path" ]; then
            detail="$(sha256sum < "$path")" || return 1
            mode=plain
            if [ -x "$path" ]; then mode=executable; fi
            printf 'file\0%s\0%s\0%s\0' "$name" "$mode" "${detail%% *}"
        else
            echo "image identity: '$path' is not a file, directory or link" >&2
            return 1
        fi
    done
}

# image_fingerprint CONTEXT [BUILD_ARG...]
# Prints 16 hexadecimal digits, or fails without printing anything.
image_fingerprint() (
    set -o pipefail
    shopt -s dotglob nullglob
    context="$1"
    shift
    # The build follows a linked Dockerfile, so what it says counts, not only where it is.
    recipe="$(sha256sum < "$context/Dockerfile")" || exit 1
    sum="$({ context_inventory "$context" && printf 'argument\0%s\0' "$recipe" "$@"; } | sha256sum)" || exit 1
    printf '%s\n' "${sum:0:16}"
)
