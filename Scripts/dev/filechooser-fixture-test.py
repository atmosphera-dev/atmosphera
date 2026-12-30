#!/usr/bin/env python3
"""Fixture replies are published whole; socket names do not depend on labels."""
import json
from pathlib import Path
import sys
from unittest.mock import patch

from filechooser_fixture import listing_socket
from filechooser_operation_files import publish_reply


def checks(root):
    root.mkdir()
    results = []
    target = root / "reply.done"
    original_write = Path.write_text
    observed = []

    def interrupted_write(path, text, *args, **kwargs):
        original_write(path, text[:1])
        observed.append(target.exists())
        return original_write(path, text, *args, **kwargs)

    with patch.object(Path, "write_text", interrupted_write):
        publish_reply(target, {"ok": True, "payload": "x" * 10000})
    results.append({"case": "fixtures.reply-whole", "pass": observed == [False]
                    and json.loads(target.read_text())["ok"]})
    folder = root / ("long-label-" + "x" * 100)
    folder.mkdir()
    before = Path.cwd()
    try:
        listing_socket(folder)
        passed = (folder / "socket").is_socket() and Path.cwd() == before
    except OSError:
        passed = False
    results.append({"case": "fixtures.socket-long-label", "pass": passed})
    try:
        listing_socket(folder)
    except OSError:
        passed = Path.cwd() == before
    else:
        passed = False
    results.append({"case": "fixtures.socket-restores-cwd", "pass": passed})
    return results


if __name__ == "__main__":
    rows = checks(Path(sys.argv[1]))
    print(json.dumps(rows))
    raise SystemExit(0 if all(row["pass"] for row in rows) else 1)
