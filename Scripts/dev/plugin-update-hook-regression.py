#!/usr/bin/env python3
"""Exercise the update hook against a local catalog in the overlay guest."""

import hashlib
import json
import re
import shutil
import tempfile
import time
from pathlib import Path

from plugin_core_probe import manifest, parse_guest_args, put_json, require, run_probe


def check(source, work, output, env):
    config = work / "config"
    catalog = work / "catalog"
    url = catalog.as_uri()
    names = ("hook-target", "hook-control")
    prefix = hashlib.sha256(url.encode()).hexdigest()[:6]
    keys = [f"{prefix}:{name}" for name in names]
    states = {"hook-owner": {"enabled": True, "sourceUrl": None}}
    rows = []
    for name, key in zip(names, keys):
        payload = catalog / name
        manifest(payload, name, "1.1.0")
        descriptor = json.loads((payload / "manifest.json").read_text())
        if name == names[0]:
            descriptor["entryPoints"]["main"] = "New.qml"
            put_json(payload / "manifest.json", descriptor)
            (payload / "Main.qml").unlink()
            (payload / "New.qml").write_text("import QtQuick\nItem { brokenSyntax: }\n")
        rows.append(descriptor)
        states[key] = {"enabled": True, "sourceUrl": url}
    for name, key in [("hook-owner", "hook-owner"), *zip(names, keys)]:
        folder = config / "plugins" / key
        manifest(folder / "1.0.0", name, "1.0.0")
        put_json(folder / ".versions.json", {"active": "1.0.0", "previous": None})
    manifest(work / "working", names[0], "1.0.0")
    put_json(catalog / "registry.json", {"plugins": rows})
    put_json(config / "plugins.json", {"version": 6, "states": states,
                                        "sources": [{"name": "Hook fixture", "url": url, "enabled": True}]})
    wallpapers = work / "wallpapers"
    wallpapers.mkdir()
    (config / "settings").mkdir()
    put_json(config / "settings" / "wallpaper.json", {"directory": str(wallpapers)})
    shutil.copyfile(source / "Assets/ColorScheme/MacOS/MacOS.json", config / "colors.json")

    # A fresh private cache keeps unrelated release polling off the network.
    github = work / "github.json"
    put_json(github, {"version": "0.0.0", "qsVersion": "0.0.0", "timestamp": int(time.time())})
    rc, log = run_probe(source, work, output, "plugin-update-hook-probe.qml",
                        dict(env, ATMOSPHERA_GITHUB_FILE=str(github)))
    require(rc == 0 and "PLUGIN_UPDATE_HOOK_PASS: clear retry serves the installed runtime" in log,
            "hook contract failed (see run.log)")
    diagnostics = [line for line in log.splitlines() if re.search(r"\b(?:WARN|ERROR|CRITICAL)\s+qml[:.]", line)]
    require(len(diagnostics) == 4 and "Update not claimed: " + keys[0] in diagnostics[0]
             and "Update claim failed: " + keys[0] + " Error: fixture declines by throwing" in diagnostics[1]
             and "1.1.0/New.qml" in diagnostics[2]
             and "PluginStore" in diagnostics[3]
             and f"operation=reload plugin={keys[0]} phase=load code=runtime detail=load/runtime: plugin-components"
             in diagnostics[3],
             "expected claim, broken entry point and one reload outcome diagnostic (see run.log)")
    for message in re.findall(r"PLUGIN_UPDATE_HOOK_PASS: (.+)", log):
        print(f"PASS: {message}")
    for key, active, previous in [(keys[0], "1.0.0", "1.1.0"), (keys[1], "1.1.0", "1.0.0")]:
        selection = json.loads((config / "plugins" / key / ".versions.json").read_text())
        require((selection["active"], selection["previous"]) == (active, previous), f"wrong disk selection: {key}")
    print("PASS: on-disk selections after rollback, cancellation, and normal update")


if __name__ == "__main__":
    src, out, environment = parse_guest_args(__doc__)
    with tempfile.TemporaryDirectory(prefix="update-hook-") as sandbox:
        check(src, Path(sandbox), out, environment)
