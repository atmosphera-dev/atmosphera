#!/usr/bin/env python3
"""Run the foreground DevMode FUSE daemon or clean up its stale mount."""

import argparse
import os
import subprocess
import sys

from src.devmode.overlay import cleanup_stale_mount, prepare_mount
from src.devmode.paths import devmode_paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cleanup", action="store_true")
    parser.add_argument("--unit", default="")
    args = parser.parse_args()
    try:
        paths = devmode_paths()
        if args.cleanup:
            cleanup_stale_mount(paths)
        else:
            command = prepare_mount(paths, args.unit)
            if command is not None:
                os.execvp(command[0], command)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"atmosphera-devmode-mount: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
