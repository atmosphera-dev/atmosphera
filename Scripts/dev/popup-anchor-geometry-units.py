#!/usr/bin/env python3
"""Check popup anchor geometry and live invalidation in the overlay guest."""

import os
from pathlib import Path
import tempfile

from plugin_core_probe import FIXTURES, parse_guest_args, put_json, require, run_probe


def main():
    source, output, env = parse_guest_args(__doc__)
    with tempfile.TemporaryDirectory(prefix="popup-anchor-", dir=os.environ["TMPDIR"]) as scratch:
        work = Path(scratch)
        config = work / "config"
        config.mkdir()
        put_json(config / "settings.json", {"settingsVersion": 63})
        fixture = work / "popup-anchor-geometry-units.qml"
        fixture.write_text((FIXTURES / fixture.name).read_text().replace(
            '"../../../Helpers/PopupAnchorGeometry.js"', '"./Helpers/PopupAnchorGeometry.js"', 1))
        rc, log = run_probe(source, work, output, fixture, env)
    for line in log.splitlines():
        if "POPUP_ANCHOR_" in line:
            print(line)
    require(rc == 0 and log.count("POPUP_ANCHOR_UNITS_PASS") == 1
            and "POPUP_ANCHOR_FAIL" not in log, f"See {output / 'run.log'}")


if __name__ == "__main__":
    main()
