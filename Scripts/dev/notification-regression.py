#!/usr/bin/env python3
"""Run the notification, toast and OSD fixtures against a shell source tree.

Guest only: needs a Wayland session in WAYLAND_DISPLAY, python-gobject and a
disk-backed TMPDIR.
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from fixture_profile import isolated_profile
from fixtures.event_session import private_session
from plugin_core_probe import copy_shell_tree

FIXTURES = Path(__file__).resolve().parent / "fixtures/notifications"
CASES = ("units", "actions", "intents", "new-output", "opacity", "durations", "rules", "rules-edit", "rules-retry", "rules-commit", "rules-race", "small-screen")
FAILURES = ("NOTIFICATION_FAIL", "Binding loop detected")


def passed(status, log):
    return status == 0 and log.count("NOTIFICATION_PASS") == 1 and not any(sign in log for sign in FAILURES)


def read_ppm(path):
    magic, width, height, depth, pixels = path.read_bytes().split(maxsplit=4)
    assert (magic, depth) == (b"P6", b"255"), path
    return int(width), int(height), pixels


def clear_background_keeps_text(output):
    """The capture has no alpha: a pixel nothing painted is black."""
    width, _height, opaque = read_ppm(output / "opaque.ppm")
    clear = read_ppm(output / "clear.ppm")[2]
    corner = 3 * (width * 8 + width // 8)
    return any(opaque[corner:corner + 3]) and not any(clear[corner:corner + 3]) and max(clear) > 128


def unreplaceable(path):
    """Command prefix that makes a rename over the file fail, after a write beside it worked."""
    path.write_text('{"rules": []}\n')
    return ["bwrap", "--dev-bind", "/", "/", "--bind", str(path), str(path), "--"]


def run_case(name, source, output, session):
    with tempfile.TemporaryDirectory(prefix="notif-", dir=os.environ["TMPDIR"]) as scratch:
        work = Path(scratch)
        shell = copy_shell_tree(source, work)
        for fixture in FIXTURES.iterdir():
            (shell / fixture.name).write_text(fixture.read_text().replace('"../../../../Helpers/', '"./Helpers/'))
        config = work / "settings"
        config.mkdir()
        (config / "settings.json").write_text(json.dumps({"settingsVersion": 63}))
        runtime = work / "r"
        runtime.mkdir(mode=0o700)
        env = isolated_profile(work / "p")
        env.update(session, NOTIFICATION_OUTPUT=str(output), XDG_RUNTIME_DIR=str(runtime), QT_FORCE_STDERR_LOGGING="1",
                   DBUS_SYSTEM_BUS_ADDRESS=f"unix:path={runtime / 'bus'}",
                   ATMOSPHERA_CONFIG_DIR=f"{config}/", ATMOSPHERA_SETTINGS_FILE=str(config / "settings.json"))
        if name == "units":
            env["TZ"] = "America/New_York"
        command = ["qs", "--no-color", "-n", "-p", str(shell / f"{name}.qml")]
        if name == "rules-commit":
            command = [*unreplaceable(config / "notification-rules.json"), *command]
        command = private_session(runtime, command)
        with (output / f"{name}.log").open("w") as log:
            result = subprocess.run(["timeout", "--kill-after=5s", "60s", *command], env=env,
                                    stdout=log, stderr=subprocess.STDOUT, timeout=70)
    ok = passed(result.returncode, (output / f"{name}.log").read_text(errors="replace"))
    return ok and (name != "opacity" or clear_background_keeps_text(output))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", choices=CASES, action="append")
    args = parser.parse_args()
    if Path.home() != Path("/home/tester") or not Path(os.environ.get("TMPDIR", "/tmp")).is_relative_to("/home/tester"):
        parser.error("run as tester in the test VM with TMPDIR in its workspace")
    display = Path(os.environ.get("XDG_RUNTIME_DIR", "")) / os.environ.get("WAYLAND_DISPLAY", "")
    if not display.is_socket():
        parser.error("WAYLAND_DISPLAY names no session")
    # Absolute, because each case gets a runtime directory of its own.
    session = {"WAYLAND_DISPLAY": str(display)}
    args.output.mkdir(parents=True)
    failed = []
    for name in args.case or CASES:
        ok = run_case(name, args.source.resolve(), args.output.resolve(), session)
        print("PASS" if ok else "FAIL", name)
        if not ok:
            failed.append(name)
            for line in (args.output / f"{name}.log").read_text(errors="replace").splitlines():
                if any(sign in line for sign in (*FAILURES, "Error:")):
                    print("  " + line)
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
