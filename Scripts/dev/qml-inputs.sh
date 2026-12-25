# shellcheck shell=bash
# Which .qml files a developer tool works on. Sourced by qmlfmt.sh and qmllint.sh.

find_qml_files() (
    set -o pipefail
    if [ $# -gt 0 ]; then
        find "$@" -name '*.qml' -type f -print0
    else
        find . -name '*.qml' -type f ! -path './.git/*' -print0
    fi | LC_ALL=C sort -z
)

# collect_qml_inputs [PATH...]
# Sets QML_INPUTS to every .qml file the paths name or contain, each file once, or
# the current directory's without a path. Fails if a path is missing, a link, or
# can't be read completely: a tool must not report a verdict on part of its input.
collect_qml_inputs() {
    local path index
    local -a paths=() found=() real=()
    local -A seen=()
    QML_INPUTS=()
    for path in "$@"; do
        if [ -L "$path" ]; then
            echo "QML inputs: '$path' is a symbolic link; name the file or directory itself." >&2
            return 1
        fi
        # find would read these as options or expressions.
        case "$path" in -*|'('*|')'*|','*|'!'*) path="./$path" ;; esac
        paths+=("$path")
    done
    # wait returns the status of the process substitution, which mapfile can't see.
    mapfile -d '' -t found < <(find_qml_files "${paths[@]}")
    if ! wait "$!"; then
        echo "QML inputs: could not read every path." >&2
        return 1
    fi
    [ "${#found[@]}" -gt 0 ] || return 0
    mapfile -d '' -t real < <(printf '%s\0' "${found[@]}" | xargs -0 realpath -ez --)
    if ! wait "$!" || [ "${#real[@]}" -ne "${#found[@]}" ]; then
        echo "QML inputs: a file disappeared while collecting." >&2
        return 1
    fi
    for index in "${!found[@]}"; do
        path="${real[index]}"
        if [ -z "${seen["$path"]:-}" ]; then
            seen["$path"]=1
            QML_INPUTS+=("${found[index]}")
        fi
    done
}
