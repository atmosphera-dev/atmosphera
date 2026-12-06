#!/usr/bin/env python3
"""Check the selected native payload for retired routes, without loading it."""
import argparse
import json
import stat
from pathlib import Path

from plugin_source_policy import assess


def raise_walk_error(error):
    """An unreadable directory is not an empty, compliant directory."""
    raise error


def payload_sources(root):
    """Enumerate regular source in the payload without following links."""
    if not root.is_absolute() or not stat.S_ISDIR(root.lstat().st_mode):
        raise ValueError("Expected an absolute payload directory")
    for directory, _, filenames in root.walk(on_error=raise_walk_error):
        for name in filenames:
            path = directory / name
            if name != "qmldir" and path.suffix not in {".qml", ".js", ".mjs"}:
                continue
            mode = path.lstat().st_mode
            if stat.S_ISREG(mode):
                yield path.relative_to(root)


def check_payload(root):
    """Translate only shared retired-route findings to the worker protocol."""
    try:
        hits = assess(root, list(payload_sources(root))).retired
    except (OSError, ValueError):
        return {"status": "check-error"}
    if not hits:
        return {"status": "accepted"}
    return {"status": "retired-route", "findings": [
        {"file": hit.path.as_posix(), "line": hit.line, "route": hit.route, "replacement": hit.replacement}
        for hit in sorted(hits, key=lambda item: (item.path.as_posix(), item.line, item.route, item.replacement))
    ]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    print(json.dumps(check_payload(parser.parse_args().root), separators=(",", ":")))


if __name__ == "__main__":
    main()
