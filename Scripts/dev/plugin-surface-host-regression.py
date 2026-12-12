#!/usr/bin/env python3
"""Observe real preview Items and revision transitions in a private guest shell."""

import json
import os
from pathlib import Path
import re
import tempfile

from plugin_core_probe import manifest, parse_guest_args, put_json, require, run_probe
from plugin_construction_fixture import observe_entry


PLUGIN_KEYS = ("surface-a", "surface-b")
ENTRIES = {"barWidget": "Parts/Strip.qml", "panel": "Parts/Body.qml",
           "desktopWidget": "Parts/Tile.qml", "controlCenterWidget": "Parts/Button.qml"}
CASES = ("theme-construction", "geometry", "isolation", "last-good", "creation-failed", "newest", "containment", "release")
THEME_CASES = ("retire", "quit", "provider-first")


def make_revision(path, name, broken=False):
    parts = path / "Parts"
    parts.mkdir(parents=True)
    (parts / "Value.js").write_text(f'var label = "{name}"\n')
    (parts / "pixel.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="5" height="5"><rect width="5" height="5" fill="red"/></svg>\n')
    (parts / "InheritedTile.qml").write_text('import QtQuick\nRectangle { property var widgetSettings }\n')
    (parts / "Label.qml").write_text('import QtQuick\nText { text: "' + name + '" }\n'
                                    if not broken else 'import QtQuick\nText {\n  badProperty: 1\n}\n')
    for entry, relative in ENTRIES.items():
        context = {
            "barWidget": 'required property string section\n  required property int sectionWidgetIndex',
            "panel": 'required property rect panelWorkArea',
            "desktopWidget": 'widgetData: ({id: "plugin:surface-a", scale: 1})',
            "controlCenterWidget": '',
        }[entry]
        base = {"desktopWidget": "DraggableDesktopWidget", "controlCenterWidget": "InheritedTile"}.get(entry, "Rectangle")
        extra = 'required property int missingHostValue' if name == "creation" and entry == "barWidget" else ''
        preferred = ('property real contentPreferredWidth: 210\n  property real contentPreferredHeight: 140'
                     if entry == "panel" else '')
        desktop = entry == "desktopWidget"
        (path / relative).write_text(f'''import QtQuick
{"import qs.Modules.DesktopWidgets" if desktop else ""}
import "Value.js" as Value

{base} {{
  id: root
  objectName: "preview-content"
  required property var pluginApi
  {context}
  {extra}
  {preferred}
  readonly property var hostLayout: pluginApi.layoutFor(root)
  readonly property string marker: label.text + ":" + Value.label
  implicitWidth: 70
  implicitHeight: 50
  Rectangle {{ id: swatch; width: 10; height: 10; color: root.constructionColor }}
  readonly property color swatchColor: swatch.color
  readonly property bool imageReady: pixel.status === Image.Ready
  Image {{ id: pixel; source: "pixel.svg" }}
  Label {{ id: label }}
  Component.onDestruction: console.log("M8_DESTROYED|" + Value.label)
}}
''')
        if name != "installed":
            observe_entry(path / relative, "  id: root")
        else:
            text = (path / relative).read_text()
            (path / relative).write_text(text.replace("root.constructionColor", '"red"'))


def setup(work):
    config = work / "config"
    control = config / "plugins/surface-control/1.0.0"
    manifest(control, "surface-control", "1.0.0")
    put_json(control.parent / ".versions.json", {"active": "1.0.0", "previous": None})
    for key in PLUGIN_KEYS:
        installed = config / "plugins" / key / "1.0.0"
        manifest(installed, key, "1.0.0")
        make_revision(installed, "installed")
        (installed / "Never.qml").write_text("import QtQuick\nItem { property var pluginApi }\n")
        info = json.loads((installed / "manifest.json").read_text())
        info["entryPoints"].update(ENTRIES, launcherProvider="Never.qml", settings="Never.qml",
                                   desktopWidgetSettings="Never.qml", lockScreen="Never.qml")
        put_json(installed / "manifest.json", info)
        put_json(installed.parent / ".versions.json", {"active": "1.0.0", "previous": None})
    states = {key: {"enabled": key == "surface-a"} for key in PLUGIN_KEYS}
    states["surface-control"] = {"enabled": True}
    put_json(config / "plugins.json", {"version": 6, "states": states, "sources": []})
    for folder, name in (('good %?# "é"', "good"), ("bad", "bad"), ("creation", "creation"), ("skipped", "skipped"), ("new", "new"), ("escape", "escape")):
        checkout = work / folder
        make_revision(checkout, name, broken=name == "bad")
        for dont_load in ("Main.qml", "Never.qml"):
            (checkout / dont_load).write_text('import QtQuick\nItem { Component.onCompleted: console.error("M8_UNEXPECTED_ENTRY") }\n')
        put_json(checkout / "manifest.json", {"id": PLUGIN_KEYS[0], "entryPoints": {"barWidget": "Never.qml"}})
    escaped = work / "escape/Parts/Strip.qml"
    escaped.unlink()
    escaped.symlink_to(work / 'good %?# "é"/Parts/Strip.qml')


def theme_warning_counts(log):
    return {name: len(re.findall(rf"^\s*WARN[^\n]*\b{name}\.qml\b", log, re.MULTILINE))
            for name in ("PluginSurfaceApi", "PluginThemeSource")}


def check_theme_lifetime(source, out, env):
    failures = []
    for case in THEME_CASES:
        output = out / case
        output.mkdir()
        with tempfile.TemporaryDirectory(prefix="m8-theme-", dir=os.environ["TMPDIR"]) as scratch:
            work = Path(scratch)
            install = work / "config/plugins/theme-test/1.0.0"
            manifest(install, "theme-test", "1.0.0")
            info = json.loads((install / "manifest.json").read_text())
            info["entryPoints"]["barWidget"] = "BarWidget.qml"
            put_json(install / "manifest.json", info)
            put_json(install.parent / ".versions.json", {"active": "1.0.0", "previous": None})
            put_json(work / "config/plugins.json", {"version": 6, "states": {"theme-test": {"enabled": False}}, "sources": []})
            private = {key: str(work / name) for key, name in (
                ("HOME", "home"), ("XDG_CONFIG_HOME", "xdg-config"), ("XDG_CACHE_HOME", "xdg-cache"),
                ("XDG_DATA_HOME", "xdg-data"), ("XDG_STATE_HOME", "xdg-state"),
            )}
            for path in private.values():
                Path(path).mkdir()
            (install / "BarWidget.qml").write_text('''import QtQuick
Rectangle {
  required property var pluginApi
  color: pluginApi.theme.mPrimary
  width: pluginApi.theme.marginM
}
''')
            rc, log = run_probe(source, work, output, "plugin-surface-theme-lifetime.qml",
                                dict(env, **private, M8_THEME_CASE=case, M8_THEME_PAYLOAD=str(install)))
        warnings = theme_warning_counts(log)
        warnings["consumer"] = len(re.findall(r"^\s*WARN[^\n]*\bBarWidget\.qml\b", log, re.MULTILINE))
        passed = (rc == 0 and log.count(f"M8_THEME_PASS|{case}") == 1 and not any(warnings.values())
                  and not re.search(r"M8_THEME_ASSERT\||TypeError|ReferenceError", log))
        print(f"{case}: {'PASS' if passed else 'FAIL'}, theme warnings {warnings}, exit {rc}")
        if not passed:
            failures.append(str(output / "run.log"))
    return failures


def main():
    source, out, env = parse_guest_args(__doc__, loader_workspace=True)
    with tempfile.TemporaryDirectory(prefix="m8-", dir=os.environ["TMPDIR"]) as scratch:
        work = Path(scratch)
        setup(work)
        rc, log = run_probe(source, work, out, "plugin-surface-host-probe.qml",
                            dict(env, M8_FIXTURE_ROOT=str(work)))
    cases = tuple(re.findall(r"M8_PASS\|([a-z-]+)$", log, re.MULTILINE))
    absent = rc == 3 and "M8_MISSING|the shell did not render a preview Item" in log
    failed = bool(re.search(r"M8_ASSERT\||M8_UNEXPECTED_ENTRY|TypeError|ReferenceError|Binding loop|Cannot assign", log))
    lease_warnings = len(re.findall(r"^\s*WARN[^\n]*\bPluginSurfaceLease\b", log, re.MULTILINE))
    theme_warnings = theme_warning_counts(log)
    events = re.findall(r"M8_(ACKNOWLEDGED|DESTROYED|RELEASED)\|new$", log, re.MULTILINE)
    release_order = events == ["ACKNOWLEDGED", "DESTROYED", "RELEASED"]
    observed = rc == 0 and cases == CASES and release_order and not failed and lease_warnings == 0
    verdict = "RED" if absent and not failed else "GREEN" if observed and not any(theme_warnings.values()) else "INVALID"
    print(f"surface host: {verdict} ({len(cases)}/{len(CASES)} observations, "
          f"{lease_warnings} lease warnings, theme warnings {theme_warnings}, exit {rc})")
    failures = check_theme_lifetime(source, out, env) if observed else []
    if failures:
        verdict = "INVALID"
    put_json(out / "result.json", {"verdict": verdict, "cases": cases, "exit": rc,
                                  "leaseWarnings": lease_warnings, "themeWarnings": theme_warnings,
                                  "themeFailures": failures})
    require(not failures, "Theme lifetime diagnostics: " + ", ".join(failures))
    # A correctly failing baseline stays nonzero. The combined driver checks
    # the recorded RED verdict rather than accepting any nonzero exit.
    return verdict != "GREEN"


if __name__ == "__main__":
    raise SystemExit(main())
