#!/usr/bin/env python3
"""Prove real Bar delegates use source rows while visual positions stay dense."""
import argparse
import json
import os
from pathlib import Path
import shutil

from fixtures.event_session import private_session
from fixture_profile import without_shell_overrides
from plugin_core_probe import manifest, put_json
from presentation_harness import check_execution_paths, run_harness


MISSING = {"id": "plugin:selection-missing", "opaque": {"keep": True}}
PLUGIN_ID = "selection-fixture"
PLUGIN_ROW = {"id": "plugin:" + PLUGIN_ID, "instanceSettings": {"message": "placed"}}
PLUGIN_WIDGET = """import QtQuick
Item {
  id: root
  required property var pluginApi
  required property int sectionWidgetIndex
  required property int sectionWidgetsCount
  readonly property bool pillOppositeDirection: pluginApi.layoutFor(root)?.pillOppositeDirection ?? false
  implicitWidth: 20
}
"""


def seed(work, edge_widget):
    config = work / "config"
    (config / "settings").mkdir(parents=True)
    (config / "settings.json").write_text('{"settingsVersion":67}\n')
    plugin = config / "plugins" / PLUGIN_ID / "1.0.0"
    manifest(plugin, PLUGIN_ID, "1.0.0")
    info = json.loads((plugin / "manifest.json").read_text())
    info["entryPoints"]["barWidget"] = "Bar.qml"
    info["metadata"]["defaultSettings"] = {"message": "default"}
    info["metadata"]["settingsSchema"]["fields"]["message"] = {
        "editorUsage": "configuration", "type": "String"
    }
    put_json(plugin / "manifest.json", info)
    (plugin / "Bar.qml").write_text(PLUGIN_WIDGET)
    put_json(plugin.parent / ".versions.json", {"active": "1.0.0", "previous": None})
    put_json(config / "plugins.json", {"version": 6, "sources": [],
                                       "states": {PLUGIN_ID: {"enabled": True}}})
    put_json(config / "settings/bar.json", {"position": "top", "widgets": {
        "left": [MISSING, {"id": edge_widget}],
        "center": [MISSING, PLUGIN_ROW],
        "right": [MISSING, {"id": "Spacer", "width": 73}],
    }})


def run_fixture(shell, fixture, work, display, marker, edge_widget=""):
    work.mkdir()
    for name in ("runtime", "home", "cache", "state", "data"):
        (work / name).mkdir(mode=0o700)
    env = dict(without_shell_overrides(), HOME=str(work / "home"), XDG_RUNTIME_DIR=str(work / "runtime"),
               XDG_DATA_HOME=str(work / "data"), WAYLAND_DISPLAY=str(display), QT_QPA_PLATFORM="wayland",
               ATMOSPHERA_CONFIG_DIR=str(work / "config"), ATMOSPHERA_CACHE_DIR=str(work / "cache"),
               ATMOSPHERA_STATE_DIR=str(work / "state"), QML_DISABLE_DISK_CACHE="1",
               ATMOSPHERA_UPGRADELOG_URL="http://127.0.0.1:9",
               QT_QUICK_BACKEND="software", BAR_SELECTION_EDGE_WIDGET=edge_widget)
    if edge_widget:
        seed(work, edge_widget)
    command = private_session(work / "runtime", ["qs", "-p", shell / fixture, "--no-color"])
    execution = run_harness(command, work, env, 45)
    log = (work / "shell.log").read_text(errors="replace")
    for line in log.splitlines():
        if "BAR_SELECTION" in line:
            print(line, flush=True)
    assert execution["cleanup_complete"] and execution["exit_code"] == 0, (work, execution)
    assert marker in log and "BAR_SELECTION_ASSERT:" not in log, (work, marker)
    if edge_widget:
        rows = json.loads((work / "config/settings/bar.json").read_text())["widgets"]
        assert rows["left"] == [MISSING, {"id": edge_widget}], rows
        assert rows["center"] == [MISSING, PLUGIN_ROW], rows
        assert rows["right"] == [{"id": "Spacer", "width": 91}], rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--bar-only", action="store_true", help="Run the real bar against a parent without the JS helper")
    args = parser.parse_args()
    source, workspace = args.source.resolve(), args.workspace.resolve()
    check_execution_paths(parser, workspace, source=source)
    display = Path(os.environ["XDG_RUNTIME_DIR"]) / os.environ["WAYLAND_DISPLAY"]
    assert display.is_socket(), "guest Wayland session required"
    workspace.mkdir()
    shell = workspace / "shell"
    shutil.copytree(source, shell, ignore=shutil.ignore_patterns(".git", ".envrc", "__pycache__"))
    fixtures = Path(__file__).with_name("fixtures")
    bar = "bar-widget-selection.qml"
    shutil.copyfile(fixtures / bar, shell / bar)
    if not args.bar_only:
        entry = "bar-widget-selection-unit-entry.qml"
        unit_path = Path("Scripts/dev/fixtures/bar-widget-selection-units.qml")
        (shell / entry).write_text(f'import QtQuick\nItem {{ Loader {{ source: "{unit_path}" }} }}\n')
        shutil.copyfile(fixtures / unit_path.name, shell / unit_path)
        run_fixture(shell, entry, workspace / "units", display, "BAR_SELECTION_UNITS_PASS")
    for edge in ("ActiveWindow", "MediaMini"):
        run_fixture(shell, bar, workspace / edge, display, "BAR_SELECTION_PASS: " + edge, edge)


if __name__ == "__main__":
    main()
