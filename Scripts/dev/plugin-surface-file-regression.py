#!/usr/bin/env python3
"""Observe plain file previews and their revision holds in a private guest shell."""

import os
from pathlib import Path
import re
import tempfile

from plugin_core_probe import manifest, parse_guest_args, put_json, run_probe


CASES = ("admission", "plain", "edited", "last-good", "context", "multiline-context", "release")


def setup(work):
    config = work / "config"
    control = config / "plugins/surface-control/1.0.0"
    manifest(control, "surface-control", "1.0.0")
    put_json(control.parent / ".versions.json", {"active": "1.0.0", "previous": None})
    put_json(config / "plugins.json", {"version": 6, "states": {"surface-control": {"enabled": True}}, "sources": []})
    for name, contents in {
        "plain": 'Rectangle { implicitWidth: 200; implicitHeight: 100; color: "orange" }',
        "edited": 'Rectangle { implicitWidth: 240; implicitHeight: 120; color: "teal" }',
        "broken": 'Rectangle { notAProperty: 1 }',
        "context": '''Rectangle {
  id: root
  required property var pluginApi
  property string screen: "source-screen"
  property var widgetData: ({ id: "source-data" })
  readonly property bool reachedApiIsNull: reached.apiIsNull
  Reached { id: reached }
}''',
        "bare": '''import qs.Commons
Rectangle {
  implicitWidth: 200
  implicitHeight: 100
  color: AtmoColor.mPrimary
  readonly property bool contextIsNull: pluginApi === null
  readonly property real fontSize: Style.fontSizeM
}''',
        "multiline": '''Rectangle {
  required property var
    pluginApi
  implicitWidth: 220
  implicitHeight: 110
  color: "purple"
}''',
    }.items():
        directory = work / name
        directory.mkdir()
        (directory / "Preview.qml").write_text("import QtQuick\n" + contents + "\n", encoding="utf-8")
    (work / "context/Reached.qml").write_text(
        "import QtQuick\nItem { readonly property bool apiIsNull: pluginApi === null }\n", encoding="utf-8"
    )
    (work / "escape").mkdir()
    (work / "escape/Preview.qml").symlink_to(work / "plain/Preview.qml")


def main():
    source, out, env = parse_guest_args(__doc__, loader_workspace=True)
    with tempfile.TemporaryDirectory(prefix="surface-file-", dir=os.environ["TMPDIR"]) as scratch:
        work = Path(scratch)
        setup(work)
        rc, log = run_probe(source, work, out, "plugin-surface-file-probe.qml",
                            dict(env, FILE_PREVIEW_ROOT=str(work)))
    cases = tuple(re.findall(r"FILE_PREVIEW_PASS\|([a-z-]+)$", log, re.MULTILINE))
    rejected = bool(re.search(r"FILE_PREVIEW_ASSERT\||TypeError|ReferenceError|Binding loop|Cannot assign", log))
    green = rc == 0 and cases == CASES and not rejected
    red = rc == 3 and not rejected and "FILE_PREVIEW_MISSING" in log
    verdict = "GREEN" if green else "RED" if red else "INVALID"
    put_json(out / "result.json", {"verdict": verdict, "cases": cases, "exit": rc})
    print(f"file preview: {verdict} ({len(cases)}/{len(CASES)} observations, exit {rc})")
    return not green


if __name__ == "__main__":
    raise SystemExit(main())
