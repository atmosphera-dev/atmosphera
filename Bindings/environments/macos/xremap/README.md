# xremap (macOS environment)

User-level key remapping: modmap for the laptop keyboard bottom row, and keymaps
for text navigation, app shortcuts, terminal fixes, and niri navigation.

## Files

- `atmosphera-xremap.yml` — deployed to `~/.config/xremap/atmosphera-xremap.yml`.
- `atmosphera-xremap-niri.yml` — deployed next to it and used only on niri: Ctrl+arrows
  focus columns and workspaces through `niri msg`.

## Service

Atmosphera starts `xremap-atmosphera.service` when the macOS style is chosen and stops it
when it isn't. There is nothing to enable. Don't run a second xremap next to it: both
would handle the same keyboards.

Requires `xremap` built with a niri backend (e.g. `xremap-niri-bin` on AUR) and membership
of the `input` group. That group lets every program you run read all keys you type; see
"macOS-style shortcuts" in the main README.

## Coupling to keyd

No adjustment is needed. The modifier swap in `atmosphera-xremap.yml` applies only to the
built-in keyboard itself. While keyd holds that keyboard, keyd does the swap, and xremap
applies its other maps to keyd's virtual keyboard.
