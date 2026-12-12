#!/usr/bin/env python3
"""Check runtime data paths and the install store lifecycle in the overlay guest."""

import json
import re
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

from plugin_core_probe import manifest, parse_guest_args, put_json, require, run_probe, store_diagnostic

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
    shutil.copyfile(source / "Assets/ColorScheme/MacOS/MacOS.json", config / "colors.json")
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
        require(result.returncode == 0, f"{action} failed: {store_diagnostic(result)}")
        return json.loads(result.stdout)["value"]

    store("stage", json.dumps({"kind": "local", "path": str(catalog)}))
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


def check_cleanup_retry(source, work, output, env):
    config = work / "config"
    plugins = config / "plugins"
    folder = plugins / PLUGIN
    manifest(folder / "1.0.0", PLUGIN, "1.0.0")
    put_json(folder / ".versions.json", {"active": "1.0.0", "previous": None})
    put_json(config / "plugins.json", {"version": 6, "sources": [], "states": {
        PLUGIN: {"enabled": True, "sourceUrl": None}}})
    shutil.copyfile(source / "Assets/ColorScheme/MacOS/MacOS.json", config / "colors.json")
    data = folder / "data"
    blocked = data / "protected"
    blocked.mkdir(parents=True)
    saved = blocked / "saved"
    saved.write_text("old lifetime")
    blocked.chmod(0o500)
    try:
        rc, log = run_probe(source, work, output, "plugin-data-cleanup-probe.qml", env)
        require(rc == 0 and "PLUGIN_DATA_CLEANUP_PASS: reported failure with retired selection" in log,
                "uninstall did not report incomplete cleanup (see cleanup/run.log)")
        diagnostics = [line for line in log.splitlines() if re.search(r"\b(?:WARN|ERROR|CRITICAL)\s+qml[:.]", line)]
        require(len(diagnostics) == 1 and "PluginStore" in diagnostics[0]
                and "operation=remove plugin=" + PLUGIN in diagnostics[0]
                and "phase=remove code=cleanup-pending" in diagnostics[0]
                and str(blocked) in diagnostics[0],
                f"expected one typed cleanup diagnostic (see cleanup/run.log): {diagnostics}")
        require(saved.read_text() == "old lifetime", "failed cleanup lost the blocked data")

        def store(action, *args):
            keys = () if action in ("scan", "bootstrap") else (PLUGIN,)
            return subprocess.run(["python3", "-B", str(source / "Scripts/python/plugin-install-store.py"),
                                   action, str(plugins), *keys, *args], capture_output=True, text=True, timeout=8)

        scanned = store("bootstrap", str(source / "builtin/plugins"))
        require(scanned.returncode == 0 and json.loads(scanned.stdout)["value"][PLUGIN]["cleanupPending"],
                f"cleanup intent did not survive a new process: {store_diagnostic(scanned)}")
        catalog = work / "catalog"
        manifest(catalog / PLUGIN, PLUGIN, "1.0.0")
        staged = store("stage", json.dumps({"kind": "local", "path": str(catalog)}))
        require(staged.returncode == 0, f"staging changed removal status: {store_diagnostic(staged)}")
        activated = store("activate", "1.0.0", "")
        require(activated.returncode != 0 and json.loads(activated.stdout)["code"] == "cleanup-pending"
                and str(blocked) in json.loads(activated.stdout)["detail"],
                f"reinstall accepted old data: {activated.stdout} {activated.stderr}")
        require(store("ensure-data").returncode != 0, "data API accepted a retired selection")
        require(saved.read_text() == "old lifetime", "blocked data changed after rejected activation")
    finally:
        blocked.chmod(0o700)

    retried = store("remove")
    require(retried.returncode == 0 and not json.loads(retried.stdout)["value"].get("cleanupPending") and not data.exists(),
            f"uninstall retry did not finish cleanup: {retried.stdout} {retried.stderr}")
    # Model an interruption after deleting data but before clearing the intent.
    selected = json.loads((folder / ".versions.json").read_text())
    put_json(folder / ".versions.json", dict(selected, cleanupPending=True))
    activated = store("activate", "1.0.0", "")
    require(activated.returncode == 0, f"reinstall did not resume interrupted cleanup: {store_diagnostic(activated)}")
    require(store("ensure-data").returncode == 0 and data.is_dir() and not list(data.iterdir()),
            "new lifetime did not receive a fresh data directory")
    print("PASS: uninstall reports permission failure, persists retry, and cannot reuse old data")


def main():
    source, output, env = parse_guest_args(__doc__)
    with tempfile.TemporaryDirectory(prefix="data-dir-") as work:
        check(source, Path(work), output, env)
    cleanup = output / "cleanup"
    cleanup.mkdir()
    with tempfile.TemporaryDirectory(prefix="data-dir-") as work:
        check_cleanup_retry(source, Path(work), cleanup, env)


if __name__ == "__main__":
    main()
