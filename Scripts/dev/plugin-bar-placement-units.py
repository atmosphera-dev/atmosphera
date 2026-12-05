#!/usr/bin/env python3
"""Check native bar placement lookup and binding updates in the overlay guest."""

import os
from pathlib import Path
import tempfile

from plugin_core_probe import parse_guest_args, put_json, require, run_probe


def main():
    source, output, env = parse_guest_args(__doc__)
    with tempfile.TemporaryDirectory(prefix="bpu-", dir=os.environ["TMPDIR"]) as scratch:
        work = Path(scratch)
        config = work / "config"
        (config / "settings").mkdir(parents=True)
        put_json(config / "settings.json", {"settingsVersion": 63})
        put_json(config / "settings" / "bar.json", {
            "position": "bottom", "screenOverrides": [{"name": "first", "position": "left"}],
        })
        rc, log = run_probe(source, work, output, "plugin-bar-placement-units.qml", env)
    for line in log.splitlines():
        if "BAR_PLACEMENT_UNITS_" in line:
            print(line)
    require(rc == 0 and log.count("BAR_PLACEMENT_UNITS_PASS") == 1, f"See {output / 'run.log'}")


if __name__ == "__main__":
    main()
