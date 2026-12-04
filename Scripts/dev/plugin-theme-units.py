#!/usr/bin/env python3
"""Exercise the shared theme helpers and live projection in real QML."""

import os
from pathlib import Path
import re
import tempfile

from plugin_core_probe import parse_guest_args, put_json, require, run_probe


def run_startup(source, output, env):
    startup = output / "startup"
    startup.mkdir()
    with tempfile.TemporaryDirectory(prefix="m6b-startup-", dir=os.environ["TMPDIR"]) as scratch:
        work = Path(scratch)
        config = work / "config"
        (config / "settings").mkdir(parents=True)
        put_json(config / "settings.json", {
            "settingsVersion": 63,
            "general": {"scaleRatio": 1.5, "radiusRatio": 1.5, "iRadiusRatio": 0.5,
                        "animationSpeed": 2, "shadowOffsetX": 4, "shadowOffsetY": 5},
            "bar": {"position": "left", "density": "compact", "backgroundOpacity": 0.5},
            "sessionMenu": {"useSharedOpacity": False, "backgroundOpacity": 0.75},
        })
        rc, log = run_probe(source, work, startup, "plugin-theme-startup-probe.qml.in", env)
    require(rc == 0 and log.count("THEME_STARTUP_PASS") == 1, f"See {startup / 'run.log'}")
    require(not re.search(r"WARN scene: @Commons/(Style|AtmoColor)\.qml|ReferenceError|TypeError|Binding loop", log),
            f"Theme startup diagnostics in {startup / 'run.log'}")
    print("THEME_STARTUP_PASS")


def run_locker_startup(source, output, env):
    locker = output / "locker"
    locker.mkdir()
    with tempfile.TemporaryDirectory(prefix="m6b-locker-", dir=os.environ["TMPDIR"]) as scratch:
        work = Path(scratch)
        (work / "config" / "settings").mkdir(parents=True)
        put_json(work / "config" / "settings.json", {
            "settingsVersion": 63,
            "general": {"scaleRatio": 1.5},
        })
        rc, log = run_probe(source, work, locker, "plugin-theme-locker-probe.qml.in", env,
                            {"Commons/Settings.qml": source / "Commons/LockerSettings.qml"})
    require(rc == 0 and log.count("THEME_LOCKER_PASS") == 1, f"See {locker / 'run.log'}")
    require(not re.search(r"WARN scene: @Commons/(Style|AtmoColor)\.qml|ReferenceError|TypeError|Binding loop", log),
            f"Theme locker diagnostics in {locker / 'run.log'}")
    print("THEME_LOCKER_PASS")


def main():
    source, output, env = parse_guest_args(__doc__)
    run_startup(source, output, env)
    run_locker_startup(source, output, env)
    with tempfile.TemporaryDirectory(prefix="m6b-units-", dir=os.environ["TMPDIR"]) as scratch:
        rc, log = run_probe(source, Path(scratch), output, "plugin-theme-unit-probe.qml.in", env)
    require(rc == 0 and log.count("THEME_UNITS_PASS") == 1, f"See {output / 'run.log'}")
    print("THEME_UNITS_PASS")


if __name__ == "__main__":
    main()
