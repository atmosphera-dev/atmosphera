# macOS environment

macOS-style keyboard shortcuts for the atmoshera desktop.

## What it does

- **Modifier swap** on the internal laptop keyboard (via keyd and/or xremap modmap):
  - Physical Alt (next to Space) → Super/Cmd
  - Physical Super (Win) → Alt/Option
  - Physical Ctrl (corner) stays Ctrl
- **Text navigation**: Cmd+arrows → Home/End/document extremes
- **Window navigation** (niri): Ctrl+Left/Right → column, Ctrl+Up/Down → workspace.
  Option+arrows are not remapped.
- **Terminal fixes**: Cmd+C/V/X → Ctrl+Shift+C/V/X in terminal apps; Ctrl+C stays as it is
- **Reload**: Cmd+R → Ctrl+R, except in terminals
- **Browsers**: Cmd+T/W/N, with Shift to reopen a tab or open a private window, and
  Cmd+Shift+[ and ] for the previous and next tab
- **App Switcher**: Cmd+Tab → niri's Super+Tab window switcher
- **Window management**: Cmd+F/O/Space for maximize/overview/launcher, Ctrl+W to close a tab or window
- **Screenshots**: Print/Super+Shift+5 for screen and recording
- **Typographic characters**: Alt+key emits macOS Option-key symbols via wtype
- **Zed editor**: full macOS keymap including terminal context forwarding

## Layers

See `keyd/README.md`, `niri/README.md`, `xremap/README.md`, `zed/README.md` for per-layer
detail.

## Dependencies

Required:
- `niri` — compositor
- `wtype` — used by close-tab-or-window and by niri binds for typographic characters
- `xremap` (with the niri backend, e.g. `xremap-niri-bin` on AUR)

Optional but recommended for full experience:
- `keyd` — hardware-level modifier swap and Cmd+Click support
