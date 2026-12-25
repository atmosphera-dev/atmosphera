#!/usr/bin/env python3
"""Verify the v53 power-option projection through the real ConfigQml store."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from fixture_profile import without_shell_overrides
from workspace_guard import require_disk_backed_paths


SOURCE = Path(__file__).resolve().parents[2]
PROBE = """
import ConfigQml 1.0
import QtQuick
import Quickshell
import qs.Commons
import "Commons/Migrations/SettingsMigrationSource.js" as Migration

ShellRoot {
  id: root
  readonly property var test: JSON.parse(Quickshell.env("MIGRATION_TEST"))

  function transformRows(rawRows, projectedRows) {
    const transform = eval("(" + Migration.transform + ")");
    return transform({
      raw: {settingsVersion: 52, sessionMenu: {powerOptions: rawRows}},
      values: {sessionMenu: {powerOptions: projectedRows}},
      compatibilityRaw: {},
      source: {presence: "present", prefix: []}
    }).values.sessionMenu.powerOptions;
  }

  function unitCases() {
    const lock = {action: "lock", enabled: true};
    const shutdown = {action: "shutdown", enabled: true};
    const projected = transformRows([lock], [lock, shutdown]);
    if (projected[0].keybind !== "1" || projected[1] !== shutdown || "keybind" in lock)
      throw new Error("shorter raw list must not seed an unmatched projected row");
    const noAction = {enabled: true};
    const rows = transformRows([lock, null, noAction], [null, lock, noAction]);
    if (rows[0] !== null || rows[1] !== lock || rows[2] !== noAction)
      throw new Error("malformed raw and projected rows must retain their shape");
  }

  Loader {
    active: !root.test.unit
    sourceComponent: SettingsStore {
      property bool reported: false
      legacyFile: root.test.legacy
      overridesDirectory: root.test.overrides
      evidencePath: root.test.evidence
      homeDirectory: Quickshell.env("HOME")
      defaultFont: "Sans"
      fixedFont: "Monospace"
      autoSave: false

      function observe() {
        if (reported || !ready)
          return;
        reported = true;
        console.log("MIGRATION_ROWS " + JSON.stringify({
          rows: Array.from(values.sessionMenu.powerOptions),
          scale: values.general.scaleRatio,
          source: info(["general", "scaleRatio"]).sourceId,
          dirty: dirty
        }));
        Qt.quit();
      }

      onStatusChanged: {
        if (ready)
          Qt.callLater(observe);
        else if (status === ConfigStore.Error) {
          console.error("MIGRATION_STORE_ERROR " + error);
          Qt.callLater(Qt.exit, 2);
        }
      }
    }
  }

  function runUnit() {
    try {
      unitCases();
      console.log("MIGRATION_UNIT_PASS");
      Qt.quit();
    } catch (error) {
      console.error("MIGRATION_UNIT_FAIL " + error);
      Qt.exit(2);
    }
  }

  Component.onCompleted: {
    if (test.unit)
      Qt.callLater(runUnit);
  }
}
"""


def power_cases(defaults):
    lock = {"action": "lock", "enabled": True, "opaque": [None, False]}
    shutdown = {"action": "shutdown", "enabled": False, "keybind": ""}
    custom = dict(lock, keybind="F9")
    return [
        ("null", [None, shutdown], defaults),
        ("primitive", [lock, False], defaults),
        ("missing-action", [lock, {"enabled": True, "keybind": ""}], defaults),
        ("legacy", [lock, shutdown], [dict(lock, keybind="1"), dict(shutdown, keybind="6")]),
        ("already-bound", [custom, shutdown], [custom, shutdown]),
    ]


def run_probe(probe, env, spec):
    try:
        result = subprocess.run(
            ["qs", "-p", str(probe), "--no-color"],
            env=dict(env, MIGRATION_TEST=json.dumps(spec)),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=30,
        )
    except subprocess.TimeoutExpired as error:
        raise AssertionError((error.stdout or b"").decode(errors="replace")) from error
    assert result.returncode == 0, result.stdout
    return result.stdout


def main():
    temporary = Path(os.environ["TMPDIR"])
    require_disk_backed_paths(temporary)
    defaults = json.loads((SOURCE / "Configs/defaults.json").read_text())["sessionMenu"]["powerOptions"]
    with TemporaryDirectory(dir=temporary, prefix="migration-shapes-") as directory:
        work = Path(directory)
        subprocess.run(["bash", SOURCE / "Scripts/bash/install-settings-query", SOURCE, work], check=True)
        shell = work / "Quickshell/atmosphera-settings-query"
        probe = shell / "power-options.qml"
        probe.write_text(PROBE)
        env = dict(without_shell_overrides(), QT_QPA_PLATFORM="offscreen", QML_DISABLE_DISK_CACHE="1")
        for variable, leaf in (
            ("HOME", "home"), ("XDG_CONFIG_HOME", "config"), ("XDG_CACHE_HOME", "cache"),
            ("XDG_DATA_HOME", "data"), ("XDG_STATE_HOME", "state"), ("XDG_RUNTIME_DIR", "run"),
        ):
            path = work / leaf
            path.mkdir(mode=0o700)
            env[variable] = str(path)

        for name, rows, expected in power_cases(defaults):
            case = work / name
            overrides = case / "settings"
            overrides.mkdir(parents=True)
            legacy = case / "settings.json"
            payload = json.dumps({
                "settingsVersion": 52, "general": {"scaleRatio": 1.37},
                "sessionMenu": {"powerOptions": rows},
            }, indent=2).encode() + b"\n"
            legacy.write_bytes(payload)
            output = run_probe(probe, env, dict(unit=False, legacy=str(legacy),
                               overrides=str(overrides), evidence=str(case / "evidence")))
            observed = [json.loads(line.split("MIGRATION_ROWS ", 1)[1])
                        for line in output.splitlines() if "MIGRATION_ROWS " in line]
            assert observed == [dict(rows=expected, scale=1.37, source="legacy", dirty=False)], (name, output)
            assert legacy.read_bytes() == payload and not any(overrides.iterdir()), name
            print(f"PASS {name}: effective rows and unrelated legacy value; disk bytes unchanged")

        output = run_probe(probe, env, {"unit": True})
        assert "MIGRATION_UNIT_PASS" in output, output
        print("PASS transform: shorter raw list, malformed projected rows, and input identity")


if __name__ == "__main__":
    main()
