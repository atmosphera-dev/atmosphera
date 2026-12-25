#!/usr/bin/env python3
"""Exercise the read-only snapshot against ConfigQml in a disposable profile."""

import json
import subprocess
import tempfile
from pathlib import Path

from fixture_profile import without_shell_overrides


ROOT = Path(__file__).resolve().parents[2]
KEY = "snapshot-fixture"
MANIFEST = {
    "id": KEY, "name": "Snapshot fixture", "version": "1.0.0", "author": "Atmosphera",
    "description": "Read-only settings fixture", "entryPoints": {},
    "metadata": {
        "defaultSettings": {"record": {"label": "default", "count": 1, "token": "example"},
                            "secret": "demo", "list": [], "hiddenMap": {"demoKey": "demo"}},
        "settingsSchema": {
            "version": 1, "definitions": {"secret": {"type": "String", "sensitive": True}},
            "fields": {
                "record": {"type": "Record", "open": True, "fields": {
                    "label": {"type": "String"}, "count": {"type": "Integer"}, "token": {"ref": "secret"}}},
                "secret": {"ref": "secret"}, "optionalSecret": {"ref": "secret", "optional": True},
                "optionalPublic": {"type": "String", "optional": True},
                "list": {"type": "List", "element": {"type": "Integer"}},
                "hiddenMap": {"type": "Map", "element": {"ref": "secret"}},
            },
        },
    },
}


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value) + "\n")


def main():
    with tempfile.TemporaryDirectory(prefix="snapshot-test-") as directory:
        work = Path(directory)
        config = work / "config"
        put(config / "plugins" / KEY / "1.0.0" / "manifest.json", MANIFEST)
        put(config / "plugins" / KEY / ".versions.json", {"active": "1.0.0", "previous": None})
        put(config / "plugins.json", {"version": 6, "states": {KEY: {"enabled": False, "sourceUrl": None}}, "sources": []})
        put(config / "settings" / "plugins" / f"{KEY}.json", {
            "record": {"label": "saved", "count": 9, "token": "saved nested", "unknown": "saved unknown"},
            "secret": "saved top", "optionalSecret": "saved optional", "list": [1, 2], "hiddenMap": {"savedKey": "saved"},
        })
        put(config / "settings" / "bar.json", {"position": "top", "density": "default", "fontScale": 1,
            "widgets": {"left": [{"id": "plugin:" + KEY, "instanceSettings": {"record": {"count": 14}, "list": [3]}}],
                        "center": [], "right": []}})
        env = without_shell_overrides()
        for variable, name in (("HOME", "home"), ("XDG_RUNTIME_DIR", "r"), ("XDG_CONFIG_HOME", "xdg"),
                               ("ATMOSPHERA_CONFIG_DIR", "config"), ("ATMOSPHERA_CACHE_DIR", "cache"),
                               ("ATMOSPHERA_STATE_DIR", "state")):
            path = work / name
            path.mkdir(exist_ok=True, mode=0o700)
            env[variable] = str(path)
        # The shell imports PanelWindow types even in this nonvisual fixture.
        # Invoke from an isolated test compositor with an absolute socket path.
        if not Path(env.get("WAYLAND_DISPLAY", "")).is_absolute():
            raise SystemExit("Set WAYLAND_DISPLAY to the test compositor's absolute socket path")
        env.update(QT_QPA_PLATFORM="wayland", QT_QUICK_BACKEND="software")
        fixture = ROOT / "Scripts/dev/fixtures/plugin-settings-snapshot-units.qml"
        # Quickshell derives its qs.* import map and shellDir from the entry's directory.
        with tempfile.NamedTemporaryFile(dir=ROOT, suffix=".qml", prefix="snapshot-unit-", mode="w+") as entry:
            entry.write(fixture.read_text())
            entry.flush()
            proc = subprocess.run(["qs", "--no-color", "-p", entry.name], env=env, cwd=ROOT,
                                  capture_output=True, text=True, timeout=35)
        output = proc.stdout + proc.stderr
        print(output, end="")
        if proc.returncode or "SETTINGS_SNAPSHOT_UNITS_PASS" not in output:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
