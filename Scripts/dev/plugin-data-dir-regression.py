#!/usr/bin/env python3
"""Check runtime data paths and the install store lifecycle in the overlay guest."""

import argparse
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape


ROOT = Path("/home/tester/Projects/plugin-overlay")
FIXTURES = Path(__file__).resolve().parent / "fixtures"
PLUGIN, CONTROL, DISABLED = "data-target", "data-control", "data-disabled"


def put_json(path, value):
    path.write_text(json.dumps(value) + "\n", encoding="utf-8")


def run_probe(source, work, output, fixture, env):
    shell = work / "shell"
    shutil.copytree(source, shell, ignore=shutil.ignore_patterns(".git"))
    probe = shell / "plugin-core-probe.qml"
    shutil.copyfile(FIXTURES / fixture, probe)
    runtime = work / "r"
    runtime.mkdir(mode=0o700)
    bus = work / "session.conf"
    bus.write_text(f"""<busconfig>
  <type>session</type><auth>EXTERNAL</auth>
  <listen>unix:path={escape(str(runtime / 'bus'))}</listen>
  <policy context="default">
    <allow send_destination="*"/><allow receive_sender="*"/><allow own="*"/>
  </policy>
</busconfig>
""")
    for name in ("cache", "state"):
        (work / name).mkdir()
    environment = dict(os.environ, XDG_RUNTIME_DIR=str(runtime),
                       WAYLAND_DISPLAY="/run/user/1000/wayland-1",
                       ATMOSPHERA_CONFIG_DIR=str(work / "config") + "/",
                       ATMOSPHERA_CACHE_DIR=str(work / "cache") + "/",
                       ATMOSPHERA_STATE_DIR=str(work / "state") + "/",
                       ATMOSPHERA_SETTINGS_FILE=str(work / "config" / "settings.json"),
                       ATMOSPHERA_UPGRADELOG_URL="http://127.0.0.1:9",
                       ATMOSPHERA_DEBUG="0", QT_FORCE_STDERR_LOGGING="1", **env)
    with (output / "run.log").open("w", encoding="utf-8") as log:
        result = subprocess.run(
            ["timeout", "--kill-after=5s", "30s", "dbus-run-session",
             "--config-file=" + str(bus), "--", "qs", "--no-color", "-n", "-p", str(probe)],
            env=environment, stdout=log, stderr=subprocess.STDOUT, timeout=40,
        )
    return result.returncode, (output / "run.log").read_text(errors="replace")


def parse_guest_args(description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    source, output = args.source.resolve(), args.output.resolve()
    tmp = Path(os.environ.get("TMPDIR", "/")).resolve()
    if (Path.home() != Path("/home/tester") or os.getuid() != 1000
            or not source.is_relative_to(ROOT) or not (source / "shell.qml").is_file()
            or not output.is_relative_to(ROOT) or output.is_relative_to(source)
            or not tmp.is_relative_to(ROOT / "tmp") or not tmp.is_dir()):
        parser.error("BLOCKED: run as tester with source, fresh output and TMPDIR in the guest workspace")
    sockets = list(Path("/run/user/1000").glob("niri.*.sock"))
    if len(sockets) != 1 or not Path("/run/user/1000/wayland-1").is_socket():
        parser.error("BLOCKED: expected one guest Niri socket and wayland-1")
    if output.exists():
        parser.error("BLOCKED: use a fresh --output to preserve previous evidence")
    output.mkdir(parents=True)
    return source, output, {"NIRI_SOCKET": str(sockets[0])}


def manifest(path, plugin_id, version):
    path.mkdir(parents=True)
    put_json(path / "manifest.json", {"id": plugin_id, "name": plugin_id, "version": version,
                                      "description": "Plugin lifecycle regression fixture", "author": "Atmosphera",
                                      "minAtmospheraVersion": "0.0.0", "entryPoints": {"main": "Main.qml"},
                                      "metadata": {"settingsSchema": {"version": 1, "fields": {}}}})
    (path / "Main.qml").write_text("import QtQuick\nItem { required property var pluginApi }\n")


def require(condition, message):
    if not condition:
        raise AssertionError(message)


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
