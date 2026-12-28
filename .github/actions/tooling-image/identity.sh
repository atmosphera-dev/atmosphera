# shellcheck shell=bash
# Names the cached layers of the images built from .devcontainer/Dockerfile.
# Sourced by action.yml.

# tooling_options IMAGE
# Prints the docker build options of an image. They must equal those of the
# job that builds it, or none of the cached layers match.
tooling_options() {
    case "$1" in
        dev) echo "--build-arg DEV_UID=$(id -u) --build-arg DEV_GID=$(id -g)" ;;
        image-tools) echo "--build-arg INSTALL_IMAGE_TOOLS=1" ;;
        settings-check) echo "--target settings-check" ;;
        *) echo "tooling image: unknown image '$1'" >&2; return 1 ;;
    esac
}

# tooling_entry CONTEXT IMAGE WEEK
# Prints the cache entry: a new one each week, so Arch packages stay current,
# and for each change of a build input or option.
tooling_entry() {
    local inputs="$1" image="$2" week="$3" options fingerprint
    # shellcheck source=.devcontainer/image-identity.sh
    source "$inputs/image-identity.sh" || return 1
    options="$(tooling_options "$image")" || return 1
    fingerprint="$(image_fingerprint "$inputs" "$options")" || return 1
    echo "tooling-$week-$image-$fingerprint"
}
