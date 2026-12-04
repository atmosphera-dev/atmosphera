#!/usr/bin/env python3
"""Exercise the shared theme helpers and live projection in real QML."""

import os
from pathlib import Path
import tempfile

from plugin_core_probe import parse_guest_args, require, run_probe


def main():
    source, output, env = parse_guest_args(__doc__)
    with tempfile.TemporaryDirectory(prefix="m6b-units-", dir=os.environ["TMPDIR"]) as scratch:
        rc, log = run_probe(source, Path(scratch), output, "plugin-theme-unit-probe.qml.in", env)
    require(rc == 0 and log.count("THEME_UNITS_PASS") == 1, f"See {output / 'run.log'}")
    print("THEME_UNITS_PASS")


if __name__ == "__main__":
    main()
