#!/usr/bin/env python3
"""Exercise plugin working copies in one private stock-Quickshell session.

Run as tester inside atmosphera-plugin-overlay, with TMPDIR in its workspace.
Pass a source checkout and a fresh --output, both under that workspace.
"""

import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import escape

from fixture_profile import without_shell_overrides
from guest_profile import activate_profile
from plugin_core_probe import copy_shell_tree


ROOT = Path("/home/tester/Projects/plugin-overlay")
FIXTURES = Path(__file__).resolve().parent / "fixtures"
PLUGIN = "working-copy-fixture"
CONTROL = "working-copy-control"
CASES = ("targets", "serve", "revision", "reject", "clear", "disable", "untouched")
REJECTIONS = ("relative", "missing", "no-manifest", "wrong-id")


def put_json(path, value):
    path.write_text(json.dumps(value) + "\n", encoding="utf-8")


def prepare_assets(source, directory, codepoint):
    put_json(directory / "icons.json", {"font": {"file": "icons.ttf"},
             "icons": {"working-copy-test": {"codepoint": codepoint}}})
    shutil.copyfile(source / "Assets/Fonts/tabler/atmosphera-tabler-icons.ttf", directory / "icons.ttf")


def prepare(source, work):
    shell = copy_shell_tree(source, work)
    probe = shell / "working-copy-probe.qml"
    shutil.copyfile(FIXTURES / "plugin-working-copy-probe.qml", probe)
    fixture = FIXTURES / "plugin-working-copy"

    # Deliberately unavailable local catalog: serving a working copy must not
    # ask the existing developer reload path to stage or activate an install.
    local_source = (work / "catalog").as_uri()
    key = hashlib.sha256(local_source.encode()).hexdigest()[:6] + ":" + PLUGIN
    states = {key: {"enabled": True, "sourceUrl": local_source},
              CONTROL: {"enabled": True, "sourceUrl": None}}
    config = work / "config"
    config.mkdir()
    scheme = json.loads((source / "Assets/ColorScheme/MacOS/MacOS.json").read_text())
    put_json(config / "colors.json", scheme["dark"])
    selections = []
    for plugin_key, pid in ((key, PLUGIN), (CONTROL, CONTROL)):
        version = config / "plugins" / plugin_key / "1.0.0"
        shutil.copytree(fixture, version)
        manifest = version / "manifest.json"
        data = dict(json.loads(manifest.read_text()), id=pid)
        if plugin_key == key:
            data["entryPoints"].update(icons="icons.json", wallpapers="Wallpaper.qml")
            prepare_assets(source, version, "ea03")
        put_json(manifest, data)
        selection = version.parent / ".versions.json"
        put_json(selection, {"active": "1.0.0", "previous": None})
        selections.extend((selection, manifest))
    put_json(config / "plugins.json", {"version": 6, "states": states, "sources": []})

    revisions = work / "revisions"
    for folder, label in (('revision "A"#1%', "kid"), ('revision "B"', "kid2")):
        revision = revisions / folder
        shutil.copytree(fixture, revision)
        for name in ("Label.qml", "util.js"):
            path = revision / name
            path.write_text(path.read_text().replace("base", label))
        prepare_assets(source, revision, "ea01" if label == "kid" else "ea02")
    (revisions / "no-manifest").mkdir()
    (revisions / "wrong-id").mkdir()
    put_json(revisions / "wrong-id" / "manifest.json", {"id": CONTROL})
    return probe, key, selections


def run_probe(source, output, work, niri_socket):
    probe, key, selections = prepare(source, work)
    install_before = [path.read_bytes() for path in selections]
    runtime = work / "r"
    runtime.mkdir(mode=0o700)
    bus = work / "session.conf"
    bus.write_text(f"""<busconfig>
  <type>session</type>
  <auth>EXTERNAL</auth>
  <listen>unix:path={escape(str(runtime / 'bus'))}</listen>
  <policy context="default">
    <allow send_destination="*"/>
    <allow receive_sender="*"/>
    <allow own="*"/>
  </policy>
</busconfig>
""")
    env = dict(without_shell_overrides(), XDG_RUNTIME_DIR=str(runtime),
               WAYLAND_DISPLAY="/run/user/1000/wayland-1", NIRI_SOCKET=niri_socket,
               ATMOSPHERA_CONFIG_DIR=str(work / "config") + "/",
               ATMOSPHERA_CACHE_DIR=str(work / "cache") + "/",
               ATMOSPHERA_STATE_DIR=str(work / "state") + "/",
               ATMOSPHERA_SETTINGS_FILE=str(work / "config" / "settings.json"),
               ATMOSPHERA_UPGRADELOG_URL="http://127.0.0.1:9",
               ATMOSPHERA_DEBUG="0", QT_FORCE_STDERR_LOGGING="1",
               WORKING_COPY_TEST_KEY=key, WORKING_COPY_TEST_REVISIONS=str(work / "revisions"))
    for name in ("cache", "state"):
        (work / name).mkdir()
    with (output / "run.log").open("w", encoding="utf-8") as log:
        result = subprocess.run(
            ["timeout", "--kill-after=5s", "30s", "dbus-run-session",
             "--config-file=" + str(bus), "--", "qs", "--no-color", "-n", "-p", str(probe)],
            env=env, stdout=log, stderr=subprocess.STDOUT, timeout=40,
        )
    failures = []
    if result.returncode:
        failures.append(f"probe exited {result.returncode}")
    if [path.read_bytes() if path.exists() else None for path in selections] != install_before:
        failures.append("serving a copy changed the install selection or its payload manifest")

    log = (output / "run.log").read_text(encoding="utf-8", errors="replace")
    passed = re.findall(r"WORKING_COPY_PASS: ([a-z]+)$", log, re.MULTILINE)
    if tuple(passed) != CASES:
        failures.append(f"expected {CASES}, saw {tuple(passed)}")
    lifecycles = re.findall(r"WORKING_COPY_WALLPAPERS: (.+)$", log, re.MULTILINE)
    expected_lifecycle = [f"{event} {label}" for label in ("base", "kid", "kid2", "base") for event in ("mount", "destroy")]
    if lifecycles != expected_lifecycle:
        failures.append(f"wallpaper view lifecycle out of order: {lifecycles}")
    rejections = Counter()
    unexpected_qml = []
    current_rejection = None
    for line in log.splitlines():
        if "WORKING_COPY_REJECT: " in line:
            current_rejection = line.rsplit("WORKING_COPY_REJECT: ", 1)[1]
        elif "WORKING_COPY_PASS:" in line:
            current_rejection = None
        elif "Rejected working copy for" in line:
            rejections[current_rejection] += 1
        elif re.search(r"\b(?:WARN|ERROR|CRITICAL)\s+qml[:.]", line) or re.search(
            r"\.(?:qml|js):\d+(?::\d+)?:", line
        ):
            unexpected_qml.append(line)
    if rejections != Counter(REJECTIONS):
        failures.append(f"expected one warning per rejection, saw {dict(rejections)}")
    if unexpected_qml:
        failures.append(f"{len(unexpected_qml)} unexpected QML diagnostics (see run.log)")
    return {"cases": passed, "rc": result.returncode, "rejections": dict(rejections),
            "qml_diagnostics": unexpected_qml, "failures": failures}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--guest-profile", type=Path)
    args = parser.parse_args()
    source, output = args.source.resolve(), args.output.resolve()
    tmp = Path(os.environ.get("TMPDIR", "/")).resolve()
    workspace = ROOT if args.guest_profile is None else activate_profile(args.guest_profile).workspace
    if (Path.home() != Path("/home/tester") or os.getuid() != 1000
            or not source.is_relative_to(workspace) or not (source / "shell.qml").is_file()
            or not output.is_relative_to(workspace) or output.is_relative_to(source)
            or not tmp.is_relative_to(workspace / "tmp") or not tmp.is_dir()):
        parser.error("BLOCKED: run as tester with source, fresh output and TMPDIR in the guest workspace")
    sockets = glob.glob("/run/user/1000/niri.*.sock")
    if len(sockets) != 1 or not Path("/run/user/1000/wayland-1").is_socket():
        parser.error("BLOCKED: expected one guest Niri socket and wayland-1")
    if output.exists():
        parser.error("BLOCKED: use a fresh --output to preserve previous evidence")
    output.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix="wc-", dir=tmp) as work:
        result = run_probe(source, output, Path(work), sockets[0])
    put_json(output / "result.json", result)
    for name in result["cases"]:
        print(f"PASS: {name}")
    for failure in result["failures"]:
        print(f"FAIL: {failure}")
    print("PLUGIN_WORKING_COPY_REGRESSION: " + ("FAIL" if result["failures"] else "PASS"))
    return bool(result["failures"])


if __name__ == "__main__":
    raise SystemExit(main())
