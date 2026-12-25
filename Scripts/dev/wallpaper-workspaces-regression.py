#!/usr/bin/env python3
"""Exercise wallpaper presentation on an idle Wayland test compositor.

Run in the test VM, with a disk-backed TMPDIR and the shell QML dependencies.
Use --output-name on an empty niri output, or --off-niri on a non-niri Wayland
compositor. Each invocation owns a fresh shell profile and its client windows.
"""

import argparse
import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from pathlib import Path

from fixture_profile import without_shell_overrides
from presentation_harness import require_disk_backed_paths, run_harness


FIXTURE = Path(__file__).with_name("fixtures") / "wallpaper-workspaces.qml"


def picture(path, rgb):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 96, 64, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress((b"\x00" + bytes(rgb) * 96) * 64)) + chunk(b"IEND", b""))
    return str(path)


def wait(probe, expect, seconds=6):
    deadline = time.monotonic() + seconds
    while True:
        actual = probe()
        if expect(actual) or time.monotonic() >= deadline:
            return actual
        time.sleep(0.08)


def run(entry, work, env, monitor):
    def niri(*args):
        return subprocess.check_output(["niri", "msg", "-j", *args], env=env, text=True, timeout=4)

    def action(*args):
        niri("action", *map(str, args))

    def workspace():
        return next(row for row in json.loads(niri("workspaces")) if row["output"] == monitor and row["is_active"])

    if monitor:
        rows = json.loads(niri("workspaces"))
        if not any(row["output"] == monitor for row in rows) or any(
                row["output"] == monitor and (row["name"] or row["active_window_id"] is not None) for row in rows):
            raise RuntimeError("test requires an empty niri output")
        action("focus-monitor", monitor)
        action("focus-workspace", 1)

    failures = []
    with (work / "qs.log").open("w") as log:
        # The outer presentation harness owns the process tree. Popen's
        # context manager would join without a deadline if graceful stop fails.
        shell = subprocess.Popen(["qs", "-p", entry, "--no-color"], env=env, cwd=entry.parent,
                                 stdout=log, stderr=subprocess.STDOUT)

        def ipc(method, *args, startup=False):
            reply = subprocess.run(["qs", "-p", entry, "ipc", "call", "wallpaperWorkspaces", method, *args],
                                   env=env, text=True, capture_output=True, timeout=5)
            if reply.returncode and (not startup or shell.poll() is not None):
                raise RuntimeError(f"{method}: {reply.stderr.strip()} (see {log.name})")
            return reply.stdout.strip() if reply.returncode == 0 else ""

        def status():
            return json.loads(ipc("status") or "{}")

        def check(label, expect, probe=status):
            actual = wait(probe, expect)
            ok = expect(actual)
            print(f"{'PASS' if ok else 'FAIL'} {label}: {json.dumps(actual)}", flush=True)
            if not ok:
                failures.append(label)
            return actual

        def shift(expected):
            return lambda s: s["shift"] is not None and abs(s["shift"] - expected) < 0.5

        def presented(path):
            return lambda s: s["active"] == path and s["presented"] == path

        def applied(path):
            ipc("apply", path)
            return lambda s: s["applied"] == path and presented(path)(s)

        def window(tag):
            ipc("window", tag)
            find = lambda: next((row for row in json.loads(niri("windows")) if row["title"] == tag), None)
            row = wait(find, bool)
            if row is None or row["workspace_id"] != workspace()["id"]:
                raise RuntimeError(f"fixture client {tag} did not map to the focused test workspace")
            return row["id"]

        named = False
        try:
            if not wait(lambda: json.loads(ipc("status", startup=True) or "{}"), lambda s: s.get("ready"), 20).get("ready"):
                raise RuntimeError(f"fixture never became ready (see {log.name})")
            check("actual compositor detection", lambda s: s["niri"] is bool(monitor))
            check("parallax off on fresh profile", lambda s: not s["enabled"] and shift(0)(s))
            if not monitor:
                ipc("configure")
                check("zero rendered shift off niri", lambda s: not s["niri"] and s["enabled"] and shift(0)(s))
                return bool(failures)

            first = window("mw-first")
            second = window("mw-second")
            action("focus-window", "--id", first)
            check("fresh profile still has no shift with two columns", lambda s: not s["enabled"] and shift(0)(s))
            ipc("configure")
            check("left active column shifts the desktop", shift(40))
            action("focus-window", "--id", second)
            check("right active column shifts the desktop", shift(-40))
            red = picture(work / "red.png", (211, 19, 33))
            green = picture(work / "green.png", (25, 211, 80))
            blue = picture(work / "blue.png", (30, 77, 223))
            check("apply and present on position 1", applied(red))

            colors = work / "config/colors.json"

            def palette():
                s = status()
                data = colors.read_bytes() if colors.is_file() else b""
                return [s["colorSource"], s["colorUpdates"], s["color"],
                        json.loads(data).get("mPrimary", "") if data else "",
                        hashlib.sha256(data).hexdigest() if data else ""]

            def red_palette(s):
                # Don't accept startup colors or a file whose palette isn't yet visible in AtmoColor.
                rgb = bytes.fromhex(s[2].lstrip("#"))
                return s[0] == red and s[2] == s[3] and rgb[0] > max(rgb[1:]) + 32

            before = check("palette generated from position 1 wallpaper", red_palette, palette)
            action("focus-workspace", 2)
            window("mw-lock")
            check("single column has zero shift on workspace 2", shift(0))
            check("apply and present on position 2", applied(green))
            check("lock renderer loads position 2 picture", lambda s: s["lock"] == green)
            action("focus-workspace", 1)
            check("unnamed workspace retains picture by position", presented(red))
            check("workspace switch restores its active column spot", shift(-40))
            action("focus-workspace", 2)
            check("unnamed workspace restores position 2 picture", presented(green))
            check("switch and non-first apply leave generated colors unchanged", lambda s: red_palette(before) and s == before, palette)

            action("set-workspace-name", "mw-regression")
            named = True
            check("apply and present on named workspace", applied(blue))
            action("move-workspace-to-index", "--reference", "mw-regression", 1)
            if workspace()["idx"] != 1 or workspace()["name"] != "mw-regression":
                raise RuntimeError("niri did not move the named workspace to another index")
            check("named workspace keeps its picture at the new index", presented(blue))
            check("rotation pool scanned", lambda s: s["poolSize"] == 1)
            ipc("rotate")
            rotated = str(work / "pool/rotate.png")
            check("automatic rotation presents on active workspace", presented(rotated))
            action("move-workspace-to-index", "--reference", "mw-regression", 2)
            action("focus-workspace", 1)
            check("rotation leaves inactive workspace picture intact", presented(red))
            check("lock renderer follows workspace switch", lambda s: s["lock"] == red)
            action("focus-workspace", 2)
            check("lock renderer restores rotated picture", lambda s: s["lock"] == rotated)

            action("unset-workspace-name", "mw-regression")
            named = False
            action("focus-workspace", 1)
            check("prime position 1 before entering shared mode", presented(red))
            ipc("share")
            action("focus-workspace", 2)
            check("compositor reports position 2 while sharing", lambda s: s["workspaceIndex"] == 2)
            ipc("replaceDuringModeChange", blue)
            check("replacement settles once on position 2", lambda s: presented(blue)(s)
                  and s["routeSettlements"] == ["old:cancelled:superseded", "new:ready:"])
            action("focus-workspace", 1)
            check("replacement leaves position 1 intact", presented(red))
        finally:
            try:
                if named:
                    action("unset-workspace-name", "mw-regression")
            finally:
                if shell.poll() is None:
                    ipc("stop", startup=True)
                shell.wait(timeout=155)
                if shell.returncode:
                    raise RuntimeError(f"fixture exited with {shell.returncode} (see {log.name})")
    return bool(failures)


def run_fixture(source, work, monitor):
    parent_namespace = os.environ["PRESENTATION_HARNESS_PARENT_NAMESPACE"]
    if os.readlink("/proc/self/ns/pid") == parent_namespace:
        raise RuntimeError("workspace fixture requires its private PID namespace")
    with tempfile.NamedTemporaryFile(mode="wb", suffix=".qml", prefix="mw-workspaces-", dir=source) as fixture:
        fixture.write(FIXTURE.read_bytes())
        fixture.flush()
        return run(Path(fixture.name), work, os.environ, monitor)


def main():
    if len(sys.argv) == 5 and sys.argv[1] == "--fixture-worker":
        return run_fixture(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True, help="new disk-backed profile and evidence directory")
    compositor = cli.add_mutually_exclusive_group(required=True)
    compositor.add_argument("--output-name", help="idle niri output driven by NIRI_SOCKET")
    compositor.add_argument("--off-niri", action="store_true")
    args = cli.parse_args()
    source, work = args.source.resolve(), args.output.resolve()
    require_disk_backed_paths(source, work.parent, os.environ["TMPDIR"])
    work.mkdir()
    env = dict(without_shell_overrides(), LC_ALL="C.UTF-8", QT_QPA_PLATFORM="wayland", QML_DISABLE_DISK_CACHE="1",
               MW_TEST_OUTPUT=args.output_name or "", MW_TEST_POOL=str(work / "pool"))
    for name in ("config", "cache", "state", "data", "pool", "tmp"):
        path = work / name
        path.mkdir()
        if name not in ("pool", "tmp"):
            env[f"XDG_{name.upper()}_HOME"] = str(path)
            env[f"ATMOSPHERA_{name.upper()}_DIR"] = str(path)
    env["ATMOSPHERA_SETTINGS_FILE"] = str(work / "config/settings.json")
    env["TMPDIR"] = str(work / "tmp")
    picture(work / "pool/rotate.png", (241, 141, 24))
    execution = run_harness([sys.executable, "-B", Path(__file__).resolve(), "--fixture-worker",
                             source, work, args.output_name or ""], work, env, 110)
    print((work / "shell.log").read_text(), end="")
    return not (execution["exit_code"] == 0 and not execution["timed_out"] and execution["cleanup_complete"])


if __name__ == "__main__":
    raise SystemExit(main())
