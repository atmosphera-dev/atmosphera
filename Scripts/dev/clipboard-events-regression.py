#!/usr/bin/env python3
"""Exercise cliphist database refresh and preview receipt in real Quickshell."""

import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile

from fixtures.source_delivery import link_or_copy
from fixtures.event_session import private_session

from fixture_profile import without_shell_overrides


PROBE = """\
import base64, os, select, subprocess, sys, time
from pathlib import Path

db = Path(os.environ["CLIPHIST_DB_PATH"])
log = Path(os.environ["CLIPBOARD_TEST_LISTS"])
watches = Path(os.environ["CLIPBOARD_TEST_WATCHES"])
action = sys.argv[1]
if action == "store":
    subprocess.run(["/usr/bin/cliphist", "store"], input=b"stored independently", check=True)
elif action == "replace":
    staging = db.with_name("new-db")
    env = dict(os.environ, CLIPHIST_DB_PATH=str(staging))
    subprocess.run(["/usr/bin/cliphist", "store"], input=b"replacement database", env=env, check=True)
    png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a9yoAAAAASUVORK5CYII=")
    subprocess.run(["/usr/bin/cliphist", "store"], input=png,
                   env=dict(env, CLIPBOARD_TYPE="image/png"), check=True)
    staging.replace(db)
elif action == "idle":
    # Leave one full legacy poll period idle, observing subprocess behavior.
    time.sleep(1)
    previous = log.read_text()
    time.sleep(5.5)
    assert log.read_text() == previous, "An idle clipboard started another list"
elif action == "watch-stopped":
    starts = watches.read_text().splitlines()
    assert len(starts) == 2, "Expected the initial watcher and its replacement"
    try:
        pidfd = os.pidfd_open(int(starts[-1]))
    except ProcessLookupError:
        pass
    else:
        try:
            assert select.select([pidfd], [], [], 4)[0], "Disabled clipboard retained its watcher"
        finally:
            os.close(pidfd)
elif action == "store-after-reenable":
    deadline = time.monotonic() + 4
    while len(watches.read_text().splitlines()) < 3:
        assert time.monotonic() < deadline, "Reenabled clipboard did not start a watcher"
        time.sleep(0.05)
    subprocess.run(["/usr/bin/cliphist", "store"], input=b"stored after reenable", check=True)
"""


def check_watcher_units(source):
    watcher = runpy.run_path(str(source / "Scripts/python/src/clipboard/watch-cliphist.py"))
    resolve = watcher["resolve_db_path"]
    assert resolve({"HOME": "/user"}) == Path("/user/.cache/cliphist/db")
    assert resolve({"HOME": "/user", "XDG_CACHE_HOME": "/custom cache"}) == Path("/custom cache/cliphist/db")
    assert resolve({"CLIPHIST_DB_PATH": "/explicit"}) == Path("/explicit")
    assert resolve({"CLIPHIST_DB_PATH": "/explicit"}, "db-path\t/from cliphist\n") == Path("/from cliphist")

    changes = watcher["changes"]
    event = watcher["EVENT"]
    matching = b"db\x00\x00"
    unrelated = event.pack(1, watcher["IN_MODIFY"], 0, 4) + b"tmp\x00"
    assert changes(unrelated, b"db", True) == (False, False)
    for kind in ("IN_MODIFY", "IN_CREATE", "IN_MOVED_TO", "IN_DELETE"):
        update = event.pack(1, watcher[kind], 0, len(matching)) + matching
        assert changes(unrelated + update, b"db", True) == (True, False)
        assert changes(update, b"db", False) == (True, True)
    assert changes(event.pack(-1, watcher["IN_Q_OVERFLOW"], 0, 0), b"db", True) == (True, True)


def run_fixture(source, work):
    shell = work / "source"
    shutil.copytree(source, shell, copy_function=link_or_copy,
                    ignore=shutil.ignore_patterns(".git", ".qmlls.ini", ".envrc", "__pycache__"))
    fixture = shell / "clipboard-events-test.qml"
    shutil.copyfile(shell / "Scripts/dev/fixtures/ClipboardEventsRegression.qml", fixture)
    for name in ("r", "home", "config", "cache", "bin"):
        (work / name).mkdir(mode=0o700)
    settings = json.loads((shell / "Configs/defaults.json").read_text())
    settings["appLauncher"]["enableClipboardHistory"] = True
    config = work / "config/atmosphera"
    config.mkdir()
    (config / "settings.json").write_text(json.dumps(settings))
    startup = work / "probe.py"
    startup.write_text(PROBE)
    cliphist = work / "bin/cliphist"
    cliphist.write_text("""#!/bin/sh
if [ "$1" = list ]; then
    echo list >>"$CLIPBOARD_TEST_LISTS"
fi
exec /usr/bin/cliphist "$@"
""")
    cliphist.chmod(0o755)
    python = work / "bin/python3"
    python.write_text("""#!/bin/sh
if [ "$1" = -B ] && [ "${2##*/}" = watch-cliphist.py ]; then
    if [ ! -e "$CLIPBOARD_TEST_WATCHES" ]; then
        echo "$$" >"$CLIPBOARD_TEST_WATCHES"
        exit 75
    fi
    echo "$$" >>"$CLIPBOARD_TEST_WATCHES"
fi
exec /usr/bin/python3 "$@"
""")
    python.chmod(0o755)
    # The fixture deliberately receives external database writes.
    wl_paste = work / "bin/wl-paste"
    wl_paste.write_text("#!/bin/sh\nexit 1\n")
    wl_paste.chmod(0o755)
    wayland = Path(os.environ["XDG_RUNTIME_DIR"]) / os.environ["WAYLAND_DISPLAY"]
    env = dict(without_shell_overrides(), PATH=f"{work}/bin:{os.environ['PATH']}", HOME=str(work / "home"),
               XDG_CONFIG_HOME=str(work / "config"), XDG_CACHE_HOME=str(work / "cache"),
               XDG_RUNTIME_DIR=str(work / "r"), QT_QPA_PLATFORM="wayland", WAYLAND_DISPLAY=str(wayland),
               CLIPHIST_DB_PATH=str(work / "missing" / "cliphist" / "db"),
               CLIPBOARD_TEST_PROBE=str(startup), CLIPBOARD_TEST_LISTS=str(work / "list.log"),
               CLIPBOARD_TEST_WATCHES=str(work / "watches.log"))
    command = private_session(work / "r", ["timeout", "25", "qs", "-p", str(fixture)])
    result = subprocess.run(command,
                            cwd=shell, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, timeout=30)
    assert result.returncode == 0 and "CLIPBOARD_EVENTS: PASS" in result.stdout, result.stdout
    assert "ReferenceError" not in result.stdout and "TypeError" not in result.stdout, result.stdout


def main():
    source = Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory(prefix="cb-") as directory:
        run_fixture(source, Path(directory))
    check_watcher_units(source)
    print("Clipboard database writes/replacement, idle, preview, retry and reenable: PASS")


if __name__ == "__main__":
    main()
