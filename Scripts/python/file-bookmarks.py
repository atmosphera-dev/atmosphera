#!/usr/bin/env python3
"""Edit GTK bookmarks without discarding labels or unsupported URI entries."""
import fcntl
import json
import os
from pathlib import Path
import sys
import tempfile
from urllib.parse import unquote, urlsplit


def local(uri):
    value = urlsplit(uri)
    # Ignore directory trailing slashes, not filesystem-significant link/..
    # components. Matching must preserve the same meaning as navigation.
    try:
        return (unquote(value.path, errors="strict").rstrip("/") or "/") if value.scheme == "file" and value.netloc in ("", "localhost") and value.path.startswith("/") and not value.query and not value.fragment else ""
    except UnicodeDecodeError:
        return ""


def visible_rows(rows):
    visible, seen = [], set()
    for i, row in enumerate(rows):
        folder = local(row.rstrip("\r\n").partition(" ")[0])
        if folder not in seen and os.path.isdir(folder):
            visible.append((i, folder))
            seen.add(folder)
    return visible


def move_before(rows, path, before):
    """Resolve both identities against the locked, just-read file."""
    visible = dict((folder, i) for i, folder in visible_rows(rows))
    if path not in visible:
        raise ValueError("The favorite is no longer available")
    if before is not None:
        if not isinstance(before, str) or not os.path.isabs(before) or "\0" in before:
            raise ValueError("Choose an absolute destination favorite")
        before = before.rstrip("/") or "/"
        if before not in visible:
            raise ValueError("The destination favorite is no longer available")
    if before == path:
        return rows
    # A visible place owns all its records, including their distinct labels.
    # Resolve the destination after removing them: insert before its first row.
    moved, result = [], []
    for row in rows:
        (moved if local(row.rstrip("\r\n").partition(" ")[0]) == path else result).append(row)
    destination = len(result) if before is None else next(
        i for i, row in enumerate(result) if local(row.rstrip("\r\n").partition(" ")[0]) == before)
    result[destination:destination] = moved
    # A final unterminated record must not join the next record when moved.
    # Only add a necessary separator; never strip another record's newline.
    for i in range(len(result) - 1):
        if not result[i].endswith("\n"):
            result[i] += "\n"
    return result


def move_direction(rows, path, direction):
    """Translate a visible arrow move into the same path-addressed insertion."""
    visible = [folder for _, folder in visible_rows(rows)]
    if path not in visible:
        return rows
    at = visible.index(path)
    other = at + (-1 if direction < 0 else 1)
    if not 0 <= other < len(visible):
        return rows
    destination = other if direction < 0 else other + 1
    return move_before(rows, path, visible[destination] if destination < len(visible) else None)


def edit(job):
    path = job["path"]
    if not isinstance(path, str) or not os.path.isabs(path) or "\0" in path:
        raise ValueError("Choose an absolute folder")
    path = path.rstrip("/") or "/"
    config = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
    target = (config / "gtk-3.0/bookmarks").resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.with_name(".bookmarks.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            with target.open(newline="") as stream:
                original = stream.read()
        except FileNotFoundError:
            original = ""
        rows = original.splitlines(keepends=True)
        indices = [i for i, row in enumerate(rows) if local(row.rstrip("\r\n").partition(" ")[0]) == path]
        if job["kind"] == "add":
            if not os.path.isdir(path):
                raise ValueError("Choose an existing folder")
            if not indices:
                if rows and not rows[-1].endswith("\n"):
                    rows[-1] += "\n"
                rows.append(Path(path).as_uri() + "\n")
        elif job["kind"] == "remove":
            rows = [row for i, row in enumerate(rows) if i not in indices]
        elif job["kind"] == "move":
            if "before" in job:
                rows = move_before(rows, path, job["before"])
            else:
                rows = move_direction(rows, path, job["direction"])
        else:
            raise ValueError("Unknown bookmark action")
        text = "".join(rows)
        if text != original:
            name = None
            try:
                with tempfile.NamedTemporaryFile(mode="w", newline="", dir=target.parent, prefix=".bookmarks-", delete=False) as stream:
                    name = stream.name
                    stream.write(text); stream.flush(); os.fsync(stream.fileno())
                    os.fchmod(stream.fileno(), target.stat().st_mode & 0o777 if target.exists() else 0o600)
                os.replace(name, target)
                name = None
            finally:
                if name is not None: os.unlink(name)


if __name__ == "__main__":
    try:
        edit(json.load(sys.stdin))
        print(json.dumps({"ok": True}))
    except (OSError, ValueError, KeyError) as error:
        print(json.dumps({"ok": False, "error": str(error)}))
