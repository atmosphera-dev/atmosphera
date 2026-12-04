#!/usr/bin/env python3
"""Exercise owner-aware working-copy teardown in the overlay guest."""

import json
import re
import tempfile
from pathlib import Path

from plugin_core_probe import manifest, parse_guest_args, put_json, require, run_probe


CASES = ("ordinary-ipc", "owner-disable", "owner-reload", "keep-editing",
         "busy-target", "working-copy-receipts", "owner-remove")
OWNER = "teardown-owner"
TARGETS = ("teardown-first", "teardown-second")


def payload(path, name, label):
    manifest(path, name, "1.0.0")
    (path / "Main.qml").write_text(
        "import QtQuick\nItem { required property var pluginApi; readonly property string value: "
        + json.dumps(label) + " }\n"
    )
    (path / "Settings.qml").write_text(
        'import QtQuick\nItem { required property var pluginApi; '
        'function edit() { pluginApi.field("message").set("pending"); } }\n'
    )
    info = json.loads((path / "manifest.json").read_text())
    info["entryPoints"]["settings"] = "Settings.qml"
    info["metadata"]["settingsSchema"]["fields"]["message"] = {"editorUsage": "configuration", "type": "String"}
    info["metadata"]["defaultSettings"] = {"message": "saved"}
    put_json(path / "manifest.json", info)


def check(source, work, output, env):
    config = work / "config"
    installs = config / "plugins"
    ids = (OWNER, *TARGETS, "teardown-ordinary")
    for key in ids:
        payload(installs / key / "1.0.0", key, "installed")
        put_json(installs / key / ".versions.json", {"active": "1.0.0", "previous": None})
    data = installs / OWNER / "data"
    for key in TARGETS:
        payload(data / key, key, "working")
    broken = data / "broken"
    payload(broken, TARGETS[0], "broken")
    (broken / "Main.qml").write_text("import QtQuick\nBroken {}\n")
    (broken / "Broken.qml").write_text("import QtQuick\nItem { unknownProperty: 1 }\n")
    marker = data / "marker"
    marker.write_text("keep this until owner removal\n")
    put_json(config / "plugins.json", {"version": 6, "sources": [],
                                       "states": {key: {"enabled": True, "sourceUrl": None} for key in ids}})
    settings = config / "settings"
    settings.mkdir()
    put_json(settings / "bar.json", {"widgets": {"left": [], "center": [], "right": []}})

    rc, log = run_probe(source, work, output, "plugin-owner-teardown-probe.qml", env)
    passed = tuple(re.findall(r"OWNER_TEARDOWN_PASS: (.+)$", log, re.MULTILINE))
    for name in passed:
        print(f"PASS: {name}")
    for line in log.splitlines():
        if "OWNER_TEARDOWN_FAIL:" in line:
            print(line)
    require(rc == 0 and passed == CASES, f"teardown contract failed (rc={rc}, see run.log)")
    require(not data.exists(), "owner data remains after successful removal")
    require(all((installs / key / ".versions.json").is_file() for key in TARGETS),
            "teardown removed a target's install selection")
    print("PLUGIN_OWNER_TEARDOWN_REGRESSION: PASS")


if __name__ == "__main__":
    src, out, environment = parse_guest_args(__doc__)
    with tempfile.TemporaryDirectory(prefix="td-") as sandbox:
        check(src, Path(sandbox), out, environment)
