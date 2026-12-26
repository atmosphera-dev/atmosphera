# Setup & Run

## Prerequisites

**Engine:** [`quickshell`](https://git.outfoxxed.me/quickshell/quickshell) — upstream Quickshell, available in the Arch `extra` repo.

### Arch Linux

The packages, with their minimum versions, are in step 1 of the
[manual install](../../README.md#manual-install-from-source); niri and mangowc
also need their IPC module from step 2 or 3. `packaging/aur/metadata.sh` is the
list the AUR packages use, optional features included.

`qt6-imvqml` decodes images and video thumbnails; the shell uses neither Qt's
image plugins nor ImageMagick or FFmpeg for that (see [image-sources.md](image-sources.md)). The
image tests do need `imagemagick` and `ffmpeg`, to make their fixtures.
Optional `qt6-webengine` provides PDF preview in the file chooser; without it,
PDFs show file information. In Nix that is the package's `pdfPreviewSupport`.
`wlopm` is optional too. On Labwc and other compositors that are only supported
through generic Wayland protocols, it turns the screens off and on.

### Nix

```sh
nix develop
```

Or with flakes:

```sh
nix develop github:atmosphera-dev/atmosphera
```

### Debian/Ubuntu

No packages available yet — use Nix or build from source.

## Build

The shell is QML and needs no compilation.

## Install

### From source

Follow step 4 of the [manual install](../../README.md#manual-install-from-source).
Copying the tree alone is not enough: the lock screens and the settings query
are separate Quickshell configurations that
`Scripts/bash/install-locker-configs` and `Scripts/bash/install-settings-query`
assemble, and the units, portal and policy files have places of their own.

`./install/install_scripts.sh` only links the CLI dispatcher of this checkout
into `~/.local/bin/`, or into the directory you name.

### Nix

```sh
nix build github:atmosphera-dev/atmosphera
./result/bin/atmosphera
```

`playgroundSyntaxSupport` was removed; the Playground colours code itself now. Remove the setting from overrides.

## Run

```sh
qs -c atmosphera
```

Or point to a local checkout:

```sh
qs -c atmosphera -r /path/to/atmosphera
```

With the nix package:

```sh
atmosphera
```

Configuration is loaded from `~/.config/atmosphera/`.

## Dev tools

| Tool | Purpose |
|------|---------|
| `Scripts/dev/qmlfmt.sh` | Format QML files (requires `qmlformat` from `qt6-declarative`) |
| `Scripts/dev/build-settings-search-index.py` | Rebuild settings search index |
| `Scripts/dev/apply-patch.sh` | Apply upstream patches |
| `Scripts/dev/get-patches-from-commits.sh` | Generate patch files from upstream commits |
| `Scripts/dev/shaders-compile.sh` | Pre-compile GLSL shaders |

## Testing

### Run from source

```sh
qs -c atmosphera -r /path/to/atmosphera
```

### Test notifications

```sh
./Scripts/dev/notifications-test.sh
```

### QML live edit

With the shell running, edit any `.qml` file. The plugin system watches for file changes and hot-reloads when debug mode is enabled. For core files (not plugins), restart `qs`.
