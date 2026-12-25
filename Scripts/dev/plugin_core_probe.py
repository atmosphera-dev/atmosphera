"""Private Quickshell fixture environment for the plugin core regressions."""

import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path
from xml.sax.saxutils import escape

from fixture_profile import without_shell_overrides
from guest_profile import activate_profile


ROOT = Path("/home/tester/Projects/plugin-overlay")
LEGACY_LOADER_ROOT = Path("/home/tester/Projects/atmosphera-plugin-cleanup")
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def put_json(path, value):
    path.write_text(json.dumps(value) + "\n", encoding="utf-8")


def store_diagnostic(result):
    stdout, stderr = result.stdout.strip(), result.stderr.strip()
    try:
        receipt = json.loads(stdout)
    except ValueError:
        receipt = None
    fields = ("phase", "code", "detail")
    if isinstance(receipt, dict) and all(isinstance(receipt.get(key), str) for key in fields):
        stdout = ": ".join(receipt[key] for key in fields if receipt[key])
    return "\n".join(part for part in (stdout, stderr) if part)


def copy_shell_tree(source, work):
    """Copy the input tree without copying the active fixture into itself."""
    shell = work / "shell"
    sandbox = work.resolve()

    def ignore(directory, names):
        ignored = {".git"}
        if Path(directory).resolve() == sandbox.parent:
            ignored.add(sandbox.name)
        return ignored.intersection(names)

    shutil.copytree(source, shell, ignore=ignore)
    return shell


def run_probe(source, work, output, fixture, env, replacements=None, *, config=None, limit=30):
    shell = copy_shell_tree(source, work)
    config = config if config is not None else work / "config"
    for destination, fixture_source in (replacements or {}).items():
        shutil.copyfile(fixture_source, shell / destination)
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
    environment = dict(without_shell_overrides(), XDG_RUNTIME_DIR=str(runtime),
                       WAYLAND_DISPLAY="/run/user/1000/wayland-1",
                       ATMOSPHERA_CONFIG_DIR=str(config) + "/",
                       ATMOSPHERA_CACHE_DIR=str(work / "cache") + "/",
                       ATMOSPHERA_STATE_DIR=str(work / "state") + "/",
                       ATMOSPHERA_SETTINGS_FILE=str(config / "settings.json"),
                       ATMOSPHERA_UPGRADELOG_URL="http://127.0.0.1:9",
                       ATMOSPHERA_DEBUG="0", QT_FORCE_STDERR_LOGGING="1", **env)
    with (output / "run.log").open("w", encoding="utf-8") as log:
        result = subprocess.run(
            ["timeout", "--kill-after=5s", f"{limit}s", "dbus-run-session",
             "--config-file=" + str(bus), "--", "qs", "--no-color", "-n", "-p", str(probe)],
            env=environment, stdout=log, stderr=subprocess.STDOUT, timeout=limit + 10,
        )
    return result.returncode, (output / "run.log").read_text(errors="replace")


def probe_workspaces(profile_path, legacy_loader):
    if profile_path is not None:
        workspace = activate_profile(profile_path).workspace
        return workspace, workspace / "tmp"
    # The frozen loader stages source and output in its historical checkout,
    # but temporary data must still stay under the disk-backed pool workspace.
    return (LEGACY_LOADER_ROOT if legacy_loader else ROOT), ROOT / "tmp"


def probe_paths_valid(source, output, tmp, workspace, tmp_root):
    return (source.is_relative_to(workspace) and (source / "shell.qml").is_file()
            and output.is_relative_to(workspace) and not output.is_relative_to(source)
            and tmp.is_relative_to(tmp_root) and tmp.is_dir())


def parse_guest_args(description, *, arguments=None, loader_workspace=False):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.set_defaults(guest_profile=None, legacy_loader_workspace=False)
    if loader_workspace:
        choice = parser.add_mutually_exclusive_group()
        choice.add_argument("--guest-profile", type=Path)
        choice.add_argument("--legacy-loader-workspace", action="store_true")
    for name, options in (arguments or {}).items():
        parser.add_argument(name, **options)
    args = parser.parse_args()
    workspace, tmp_root = probe_workspaces(args.guest_profile, args.legacy_loader_workspace)
    source, output = args.source.resolve(), args.output.resolve()
    tmp = Path(os.environ.get("TMPDIR", "/")).resolve()
    if (Path.home() != Path("/home/tester") or os.getuid() != 1000
            or not probe_paths_valid(source, output, tmp, workspace, tmp_root)):
        parser.error("BLOCKED: run as tester with source, fresh output and TMPDIR in the guest workspace")
    sockets = list(Path("/run/user/1000").glob("niri.*.sock"))
    if len(sockets) != 1 or not Path("/run/user/1000/wayland-1").is_socket():
        parser.error("BLOCKED: expected one guest Niri socket and wayland-1")
    if output.exists():
        parser.error("BLOCKED: use a fresh --output to preserve previous evidence")
    output.mkdir(parents=True)
    result = (source, output, {"NIRI_SOCKET": str(sockets[0])})
    return (*result, args) if arguments else result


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
