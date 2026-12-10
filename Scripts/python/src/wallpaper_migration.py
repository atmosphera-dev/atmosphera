"""Rewrite only the saved wallpaper paths that refer to a retired built-in."""

from filecmp import cmp
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit


def rewrite_builtin_wallpaper_paths(document, old_folders, new_payload, home=None):
    """Retarget exact path atoms (including dictionary keys) in owned state.

    The old install may be flat or versioned. Only the picture basename is
    stable across both layouts. Refuse the entire rewrite if a referenced
    picture cannot be found byte-for-byte in the replacement payload.
    """
    payload = Path(new_payload).resolve()
    folders = tuple(Path(folder) for folder in old_folders)
    resolved = {}

    def locate(old, folder):
        relative = old.relative_to(folder)
        if (not relative.parts or len(relative.parts) == 1
                and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", relative.name) and old.is_dir()):
            return payload
        if len(relative.parts) > 1 and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", relative.parts[0]):
            relative = Path(*relative.parts[1:])
        new = payload / relative
        if (not new.is_file() or new.is_symlink() or not old.is_file() or not cmp(old, new, shallow=False)):
            raise ValueError(f"Cannot preserve built-in wallpaper: {old}")
        return new

    def rewrite_path(value):
        uri = value.startswith("file://")
        relative_home = home is not None and value.startswith("~/")
        if uri:
            parsed = urlsplit(value)
            if parsed.netloc not in ("", "localhost") or parsed.query or parsed.fragment:
                return value
            old = Path(unquote(parsed.path))
        elif relative_home:
            old = Path(home) / value[2:]
        elif value.startswith("/"):
            old = Path(value)
        else:
            return value
        folder = next((base for base in folders if old.is_relative_to(base)), None)
        if folder is None or ".." in old.parts:
            return value
        if old not in resolved:
            resolved[old] = locate(old, folder)
        new = resolved[old]
        if uri:
            return new.as_uri()
        if relative_home and new.is_relative_to(home):
            return "~/" + str(new.relative_to(home))
        return str(new)

    def rewrite(value):
        if isinstance(value, str):
            return rewrite_path(value)
        if isinstance(value, list):
            return [rewrite(item) for item in value]
        if isinstance(value, dict):
            out = {}
            for key, item in value.items():
                target = rewrite_path(key)
                if target in out:
                    raise ValueError(f"Retargeted wallpaper paths collide: {target}")
                out[target] = rewrite(item)
            return out
        return value

    return rewrite(document)
