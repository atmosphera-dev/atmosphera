"""What the value of a manifest entry point means.

The part before the first "?" or "#" is the literal name of a file inside the
plugin; the rest belongs to the URL the shell loads it from. The shell and the
locker follow the same rule in Helpers/PluginEntryPath.js, tested with the same
examples (Scripts/dev/fixtures/plugin-entry-paths.js).
"""
from pathlib import Path
import re

SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
# Spelled out: strip() here and trim() in JavaScript don't agree on what is blank.
BLANK = re.compile(r"[ \u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]*")


def relative_path(entry):
    """Return the relative path an entry names, or None when it is not one."""
    if not isinstance(entry, str) or CONTROL.search(entry):
        return None
    path = re.split("[?#]", entry, maxsplit=1)[0]
    if BLANK.fullmatch(path) or path.startswith("/") or SCHEME.match(path) or ".." in path.split("/"):
        return None
    return Path(path)


def entry_file(directory, entry):
    """Return the regular file an entry names, unless a link leads it out of the plugin."""
    relative = relative_path(entry)
    if relative is None:
        return None
    root = Path(directory).resolve()
    target = root / relative
    return target if target.resolve().is_relative_to(root) and target.is_file() else None
