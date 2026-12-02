#!/usr/bin/env python3
"""Verify live bar and panel layout lookup in the overlay guest."""

import json
import os
import subprocess
import tempfile
from pathlib import Path

from plugin_core_probe import FIXTURES, manifest, parse_guest_args, put_json, require, run_probe


def check(source, work, output, env):
    config = work / "config"
    key = "layout-fixture"
    plugin = config / "plugins" / key / "1.0.0"
    manifest(plugin, key, "1.0.0")
    info = json.loads((plugin / "manifest.json").read_text())
    info["entryPoints"].update(barWidget="Bar.qml", panel="Panel.qml")
    info["metadata"]["defaultSettings"] = {"message": "base"}
    info["metadata"]["settingsSchema"]["fields"]["message"] = {"editorUsage": "configuration", "type": "String"}
    put_json(plugin / "manifest.json", info)
    (plugin / "Bar.qml").write_text((FIXTURES / "plugin-layout-widget.qml").read_text())
    (plugin / "Panel.qml").write_text('''import QtQuick
Item {
  id: root
  required property var pluginApi
  required property var screen
  property rect panelWorkArea
  readonly property var observedLayout: pluginApi.layoutFor(root)
  property var layoutAtCompletion: null
  readonly property real contentPreferredWidth: 180
  readonly property real contentPreferredHeight: 120
  Component.onCompleted: layoutAtCompletion = observedLayout
}
''')
    put_json(plugin.parent / ".versions.json", {"active": "1.0.0", "previous": None})
    put_json(config / "plugins.json", {"version": 6, "sources": [],
                                       "states": {key: {"enabled": True, "sourceUrl": None}}})
    outputs = json.loads(subprocess.check_output(["niri", "msg", "--json", "outputs"],
                                                env=dict(os.environ, **env), timeout=8))
    require(len(outputs) == 2, f"expected two guest outputs, got {list(outputs)}")
    first, second = sorted(outputs)
    settings = config / "settings"
    settings.mkdir()
    bar = settings / "bar.json"
    put_json(bar, {"barType": "floating", "marginHorizontal": 9, "showCapsule": True, "showOutline": True,
                   "widgets": {"left": [{"id": "Spacer"}], "right": [],
                               "center": [{"id": "plugin:" + key, "instanceSettings": {"message": "placed"}},
                                          {"id": "plugin:" + key, "instanceSettings": {"message": "sibling"}}]},
                   "screenOverrides": [{"name": first, "position": "top", "density": "mini"},
                                       {"name": second, "position": "left", "density": "spacious"}]})
    rc, log = run_probe(source, work, output, "plugin-layout-probe.qml", env,
                        {"Modules/Bar/Widgets/Spacer.qml": FIXTURES / "plugin-layout-widget.qml"})
    for line in log.splitlines():
        if "LAYOUT_" in line:
            print(line)
    require(rc == 0 and "LAYOUT_PASS: all" in log, f"layout contract failed (rc={rc}; see run.log)")
    require(not any(marker in log for marker in ("TypeError", "ReferenceError", "Binding loop detected",
                                                  "Cannot assign to non-existent property")), "unexpected QML diagnostics")
    rows = json.loads(bar.read_text())["widgets"]["center"]
    require(rows == [{"id": "plugin:" + key, "instanceSettings": {"message": "sibling"}}],
            f"unexpected persisted placement after retirement: {rows}")


if __name__ == "__main__":
    source, output, environment = parse_guest_args(__doc__)
    with tempfile.TemporaryDirectory(prefix="lay-") as sandbox:
        check(source, Path(sandbox), output, environment)
