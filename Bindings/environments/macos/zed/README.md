# Zed (macOS environment)

macOS keymap for the Zed editor: Cmd for save/undo/find/copy/paste, arrows for
line/document navigation, Option for word navigation, plus terminal-context
forwarding.

## Files

- `keymap.json`: its blocks are added to `~/.config/zed/keymap.json`.
- `previous/*.json`: earlier versions of `keymap.json`, so their blocks are still
  recognized in a user's file. Copy the old file there before you change `keymap.json`.

## Notes

Zed does not merge multiple keymap files, so `atmosphera-bindings-apply` edits the
user's own one:

- Our blocks go first. For the same key and context Zed uses the later binding, so
  the user's own wins.
- Only blocks and comments that are exactly as shipped are replaced, or removed by the
  style "none". A shipped block the user edited is theirs and stays.
- A file that isn't a valid keymap, or keeps changing during the edit, is left as it is and reported.
- Before the first change the file is copied to `keymap.json.pre-atmosphera`. An
  existing copy is never replaced.
- Saves during the edit are kept: the edit starts over from the newest one. If two come
  in at the same moment, the older one stays beside the keymap as `keymap.json.atmosphera-*`.
  Where the file system can't guarantee this (atomic exchange and file leases), an existing
  keymap is left as it is and reported.
