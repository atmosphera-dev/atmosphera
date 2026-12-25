#!/usr/bin/env python3
"""Observe real v7 plugin state across a failed migration, unrelated save and restart."""

from hashlib import sha256
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape

from fixture_profile import without_shell_overrides
from plugin_core_probe import copy_shell_tree, manifest, parse_guest_args, put_json, require
from presentation_harness import run_harness


def boot(shell, case, label, mode, environment):
    with TemporaryDirectory(prefix="wr-") as short:
        return boot_with_runtime(shell, case, label, mode, environment, Path(short))


def boot_with_runtime(shell, case, label, mode, environment, runtime):
    run = case / label
    run.mkdir()
    bus = run / "bus.conf"
    bus.write_text(f'<busconfig><type>session</type><auth>EXTERNAL</auth>'
                   f'<listen>unix:path={escape(str(runtime / "bus"))}</listen><policy context="default">'
                   '<allow send_destination="*"/><allow receive_sender="*"/></policy></busconfig>')
    env = dict(environment, XDG_RUNTIME_DIR=str(runtime), WALLPAPER_RETRY_MODE=mode)
    result = run_harness(["dbus-run-session", "--config-file=" + str(bus), "--", "qs", "-n", "--no-color",
                          "-p", str(shell / "wallpaper-migration-retry.qml")], run, env, 30)
    log = (run / "shell.log").read_text(errors="replace")
    rows = [json.loads(line.split("WALLPAPER_RETRY_RESULT: ", 1)[1])
            for line in log.splitlines() if "WALLPAPER_RETRY_RESULT: " in line]
    require(result['exit_code'] == 0 and result['cleanup_complete'] and len(rows) == 1, log)
    require(not any(bad in log for bad in ("Failed to start IPC server", "TypeError", "ReferenceError")), log)
    print(label + " " + mode + ": " + json.dumps(rows[0]), flush=True)
    return rows[0], log


def exercise(shell, output, env, mode):
    case = output / mode
    case.mkdir()
    config, cache, state = [case / name for name in ("config", "cache", "state")]
    for path in (config, cache, state):
        path.mkdir()
    built = (shell / "builtin/plugins").as_uri()
    old = sha256(built.encode()).hexdigest()[:6] + ":atmosphera-wallpapers"
    installed = config / "plugins/retry-unrelated/1.0.0"
    manifest(installed, "retry-unrelated", "1.0.0")
    put_json(installed.parent / ".versions.json", {"active": "1.0.0", "previous": None})
    put_json(config / "plugins.json", {"version": 6, "states": {old: {"enabled": True, "sourceUrl": built}},
             "sources": [{"name": "Built-in", "url": built, "enabled": True}]})
    put_json(config / "settings.json", {"settingsVersion": 65})
    fault = cache / "wallpapers.json"
    fault.mkdir()
    environment = dict(without_shell_overrides(), **env, WAYLAND_DISPLAY="/run/user/1000/wayland-1", ATMOSPHERA_CONFIG_DIR=str(config) + "/",
                       ATMOSPHERA_CACHE_DIR=str(cache) + "/", ATMOSPHERA_STATE_DIR=str(state) + "/",
                       ATMOSPHERA_SETTINGS_FILE=str(config / "settings.json"))
    before, failure = boot(shell, case, "failed-cutover", mode, environment)
    failed_receipts = [line for line in failure.splitlines() if "operation=migrate-wallpapers" in line and "code=filesystem" in line]
    require(before[:3] == [6, False, False] and len(failed_receipts) == 1 and "Is a directory" in failed_receipts[0], failure)
    fault.rmdir()
    after, retry = boot(shell, case, "retried-cutover", "retry", environment)
    intended = False if mode == "explicit-disable" else True
    require(after == [7, True, intended, True, intended], "retry lost enablement: " + repr(after))
    require(before[3:] == [None, False if mode == "explicit-disable" else None], "implicit disabled states were persisted")
    require(not any("operation=migrate-wallpapers" in line and "code=filesystem" in line for line in retry.splitlines()), retry)


if __name__ == "__main__":
    source, output, env = parse_guest_args(__doc__, loader_workspace=True)
    with TemporaryDirectory(prefix="wr-") as tmp:
        shell = copy_shell_tree(source, Path(tmp))
        shutil.copyfile(source / "Scripts/dev/fixtures/wallpaper-migration-retry.qml", shell / "wallpaper-migration-retry.qml")
        for mode in ("implicit", "explicit-disable"):
            exercise(shell, output, env, mode)
