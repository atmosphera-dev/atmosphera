#!/usr/bin/env python3
"""Create a missing emoji history file; never touch one that exists.

Prints "created" or "existing". Any other outcome is an error exit.
"""

import os
from pathlib import Path
import sys


def ensure_history(path):
    """Create path holding an empty history, unless anything is already there."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        # O_EXCL also refuses a symbolic link, whatever it points to.
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        return "existing"
    with os.fdopen(descriptor, "wb") as history:
        history.write(b"{}")
        history.flush()
        os.fsync(history.fileno())
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    return "created"


def main():
    path = Path(sys.argv[1])
    if not path.is_absolute():
        raise SystemExit("The history path must be absolute")
    print(ensure_history(path))


if __name__ == "__main__":
    main()
