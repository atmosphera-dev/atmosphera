#!/usr/bin/env python3
"""Check runtime data paths and the install store lifecycle in the overlay guest."""

import json
import re
import stat
import subprocess
import tempfile
from pathlib import Path

from plugin_core_probe import manifest, parse_guest_args, put_json, require, run_probe

PLUGIN, CONTROL, DISABLED = "data-target", "data-control", "data-disabled"


def check(source, work, output, env):
    config = work / "config"
    plugins = config / "plugins"
    for plugin_id in (PLUGIN, CONTROL, DISABLED):
        folder = plugins / plugin_id
        manifest(folder / "1.0.0", plugin_id, "1.0.0")
        put_json(folder / ".versions.json", {"active": "1.0.0", "previous": None})
    put_json(config / "plugins.json", {"version": 6, "sources": [], "states": {
        plugin_id: {"enabled": plugin_id != DISABLED, "sourceUrl": None}
        for plugin_id in (PLUGIN, CONTROL, DISABLED)}})
    rc, log = run_probe(source, work, output, "plugin-data-dir-probe.qml", env)
    require(rc == 0 and "PLUGIN_DATA_DIR_PASS: api" in log, "runtime dataDir unavailable (see run.log)")
    require(not re.search(r"\b(?:WARN|ERROR|CRITICAL)\s+qml[:.]", log), "unexpected QML diagnostics (see run.log)")
    data, other = (plugins / key / "data" for key in (PLUGIN, CONTROL))
    for path in (data, other):
        require(path.is_dir() and stat.S_IMODE(path.stat().st_mode) == 0o700, f"private data directory missing: {path}")
    require(not (plugins / DISABLED / "data").exists(), "created data before runtime API was built")
    print("PASS: runtime path, permissions and lazy creation")

    (data / "nested").mkdir()
    saved = data / "nested" / "saved"
    sentinel = other / "sentinel"
    saved.write_text("target contents")
    sentinel.write_text("other contents")
    catalog = work / "catalog"
    manifest(catalog / PLUGIN, PLUGIN, "1.1.0")

    def store(action, *args):
        result = subprocess.run(["python3", "-B", str(source / "Scripts/python/plugin-install-store.py"),
                                 action, str(plugins), PLUGIN, *args], capture_output=True, text=True, timeout=8)
        require(result.returncode == 0, f"{action} failed: {result.stderr}")
        return json.loads(result.stdout)

    store("stage", catalog.as_uri())
    updated = store("activate", "1.1.0", "")
    require(updated["manifest"]["version"] == "1.1.0" and saved.read_text() == "target contents", "update lost data")
    print("PASS: update preserves data")
    rolled_back = store("rollback")
    require(rolled_back["manifest"]["version"] == "1.0.0" and saved.read_text() == "target contents", "rollback lost data")
    print("PASS: rollback preserves data")
    removed = store("remove")
    require(removed["manifest"] is None and not data.exists(), "remove left the plugin data directory")
    require(sentinel.read_text() == "other contents", "another plugin's data changed")
    print("PASS: remove deletes only the selected plugin's data")


def main():
    source, output, env = parse_guest_args(__doc__)
    with tempfile.TemporaryDirectory(prefix="data-dir-") as work:
        check(source, Path(work), output, env)


if __name__ == "__main__":
    main()
