#!/usr/bin/env python3
"""Check the shell's first install and enable/disable order in the overlay guest."""

import json
import tempfile
from pathlib import Path

from plugin_core_probe import manifest, parse_guest_args, put_json, require, run_probe


def check(source, work, output, env):
    config = work / "config"
    settings = config / "settings"
    settings.mkdir(parents=True)
    put_json(settings / "bar.json", {"widgets": {"left": [], "center": [], "right": []}})
    catalog = work / "catalog"
    payload = catalog / "retirement-fixture"
    manifest(payload, payload.name, "1.0.0")
    put_json(catalog / "registry.json", {"plugins": [json.loads((payload / "manifest.json").read_text())]})
    put_json(config / "plugins.json", {"version": 6, "states": {}, "sources": [
        {"name": "Retirement fixture", "url": catalog.as_uri(), "enabled": True},
    ]})

    rc, log = run_probe(source, work, output, "plugin-install-retirement.qml",
                        dict(env, INSTALL_RETIREMENT_CATALOG=catalog.as_uri()))
    require(rc == 0 and "INSTALL_RETIREMENT: PASS" in log, "lifecycle assertions failed (see run.log)")
    require("INSTALL_RETIREMENT_UNIT: PASS" in log, "pending retirement assertions failed (see run.log)")
    false_unloads = [line for line in log.splitlines()
                     if "Plugin not loaded:" in line and line.endswith(":retirement-fixture")]
    require(not false_unloads, f"unload attempted without a runtime: {false_unloads!r}")
    print("PASS: first install loads without unload; disable unloads before re-enable loads")
    print("PASS: no-runtime retirement cancels pending load and detaches the settings owner")


if __name__ == "__main__":
    src, out, environment = parse_guest_args(__doc__)
    with tempfile.TemporaryDirectory(prefix="install-retire-") as sandbox:
        check(src, Path(sandbox), out, environment)
