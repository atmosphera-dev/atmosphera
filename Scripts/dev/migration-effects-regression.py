#!/usr/bin/env python3
"""Exercise migration effects through production Settings and its worker."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, redirect_stdout
import errno
import importlib.util
from io import StringIO
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from fixture_profile import without_shell_overrides
from workspace_guard import require_disk_backed_paths


PROBE = """\
import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons

ShellRoot {
  id: root

  function observeSettings() {
    if (Settings.isLoaded)
      console.log("MIGRATION_SETTINGS_READY");
  }

  Connections {
    target: Settings
    function onSettingsLoaded() { root.observeSettings(); }
  }
  Component.onCompleted: observeSettings()

  FileView {
    path: Quickshell.env("MIGRATION_PROBE_CONTROL")
    watchChanges: true
    onFileChanged: reload()
    onLoaded: {
      if (text() === "stop")
        Qt.quit();
    }
  }
}
"""

QUEUE_PROBE = """\
import QtQuick
import Quickshell
import "Helpers/MigrationEffects.js" as Effects

ShellRoot {
  function expect(test, description) {
    if (!test)
      throw new Error(description);
  }

  function checkQueue() {
    const state = Effects.createState();
    const first = {effectId: "first", version: 47, action: "clear-network-stats", arguments: {}};
    const second = {effectId: "second", version: 56, action: "migrate-color-schemes"};
    const success = {success: true, exitCode: 0, stdout: '{"status":"complete"}'};
    const transient = {success: false, exitCode: 1, stdout: '{"status":"retry","effects":[]}'};
    const invalid = {success: false, exitCode: 2, stdout: '{"status":"invalid","error":"bad"}'};
    expect(Effects.begin(state) === null, "empty queue");
    Effects.enqueue(state, [first, first]);
    let attempt = Effects.begin(state);
    expect(attempt.length === 1 && attempt[0].arguments === undefined, "duplicate or extra fields");
    Effects.enqueue(state, [first, second]);
    expect(Effects.begin(state) === null, "overlapping worker");
    expect(Effects.settle(state, [], success) === null, "stale result");
    expect(Effects.settle(state, attempt, success).status === "complete", "successful result");
    attempt = Effects.begin(state);
    expect(attempt.length === 1 && attempt[0].effectId === "second", "new work after settlement");
    expect(Effects.settle(state, attempt, transient).status === "retry", "transient result");
    const firstDelay = state.delay;
    for (let index = 0; index < 20; index++) {
      attempt = Effects.begin(state);
      expect(attempt.length === 1, "lost retry");
      Effects.settle(state, attempt, {success: false, stdout: ""});
    }
    const cappedDelay = state.delay;
    attempt = Effects.begin(state);
    Effects.settle(state, attempt, transient);
    expect(cappedDelay === 300000 && state.delay === cappedDelay && firstDelay === 1000, "bounded backoff");
    expect(Effects.settle(state, Effects.begin(state), invalid).status === "invalid", "permanent result");
    expect(state.delay === 0 && Effects.begin(state) === null, "permanent failure retried");
    Effects.enqueue(state, [first]);
    attempt = Effects.begin(state);
    Effects.retire(state);
    Effects.enqueue(state, [second]);
    expect(Effects.settle(state, attempt, success) === null && Effects.begin(state) === null,
           "retired owner accepted work");
  }

  function runQueueChecks() {
    try {
      checkQueue();
      console.log("MIGRATION_QUEUE_PASS");
      Qt.quit();
    } catch (error) {
      console.error(error);
      Qt.exit(1);
    }
  }
  Component.onCompleted: Qt.callLater(runQueueChecks)
}
"""

# workerLimit is set by name, so that a tree without a limit runs into the test's own.
HUNG_PROBE = """\
import QtQuick
import Quickshell
import "Commons/Migrations"

ShellRoot {
  MigrationEffects {
    id: migration
    stateDir: Quickshell.env("ATMOSPHERA_STATE_DIR")
    configDir: Quickshell.env("ATMOSPHERA_CONFIG_DIR")
    cacheDir: Quickshell.env("ATMOSPHERA_CACHE_DIR")
    report: outcome => {
      console.log("MIGRATION_OUTCOME " + outcome.status + " " + outcome.detail);
      if (outcome.status === "complete")
        Qt.quit();
    }
  }
  Component.onCompleted: {
    if (migration.workerLimit !== undefined)
      migration.workerLimit = 5000;
    migration.accept([{effectId: "settings-migration-47", version: 47, action: "clear-network-stats"}]);
  }
}
"""

# The first interpreter never gets to run the worker's code.
HANGING_PYTHON = """\
#!/bin/sh
if [ ! -e "$MIGRATION_HUNG" ]; then
  echo $$ > "$MIGRATION_HUNG"
  exec sleep 600
fi
exec "$MIGRATION_PYTHON" "$@"
"""

EFFECTS = {
    36: "clear-emoji-usage", 44: "create-legacy-pam", 46: "remove-legacy-pam",
    47: "clear-network-stats", 49: "clear-launcher-usage", 56: "migrate-color-schemes",
}
EFFECT_IDS = [f"settings-migration-{version}" for version in EFFECTS]
EMOJI = b'{"recent":["\\ud83d\\udc4d"],"counts":{"\\ud83d\\udc4d":3}}\n'
LEGACY = b'{ "settingsVersion": 35, "general": {"scaleRatio": 1.1} }\n'
PAM = (b"auth sufficient pam_fprintd.so timeout=-1\n"
       b"auth sufficient /run/current-system/sw/lib/security/pam_fprintd.so timeout=-1 # for NixOS\n"
       b"auth required pam_unix.so\n")
REGISTRY = "https://raw.githubusercontent.com/noctalia-dev/noctalia-colorschemes/main/registry.json"


def profile(directory):
    env = dict(without_shell_overrides(), ATMOSPHERA_DEBUG="1", ATMOSPHERA_LOCKSCREEN="0",
               QML_DISABLE_DISK_CACHE="1")
    for variable, leaf in {
        "HOME": "home", "XDG_RUNTIME_DIR": "r", "XDG_CONFIG_HOME": "xdg-config",
        "XDG_DATA_HOME": "xdg-data", "XDG_STATE_HOME": "xdg-state", "XDG_CACHE_HOME": "xdg-cache",
        "ATMOSPHERA_CONFIG_DIR": "config", "ATMOSPHERA_CACHE_DIR": "cache",
        "ATMOSPHERA_STATE_DIR": "state",
    }.items():
        path = directory / leaf
        path.mkdir(mode=0o700, parents=True)
        env[variable] = str(path)
    config = directory / "config"
    (config / "settings").mkdir()
    (config / "settings.json").write_bytes(LEGACY)
    env["ATMOSPHERA_SETTINGS_FILE"] = str(config / "settings.json")
    env["ATMOSPHERA_COLORSCHEME_MIGRATION_FIXTURE"] = str(directory / "network.json")
    (directory / "network.json").write_text("{}")
    (directory / "cache/emoji_usage.json").write_bytes(EMOJI)
    return env


@contextmanager
def cold_start(source, directory, env, log):
    control = directory / "control"
    control.write_text("run")
    with (source / "migration-effects-probe.qml").open("x") as stream:
        stream.write(PROBE)
    probe = source / "migration-effects-probe.qml"
    try:
        with log.open("w") as stream:
            process = subprocess.Popen(
                ["dbus-run-session", "--", "qs", "--no-color", "-p", str(probe)],
                env=dict(env, MIGRATION_PROBE_CONTROL=str(control)), stdout=stream,
                stderr=subprocess.STDOUT,
            )
            try:
                yield process
            finally:
                control.write_text("stop")
                try:
                    code = process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.terminate()
                    process.wait(timeout=10)
                    raise
                assert code == 0, log.read_text()
    finally:
        probe.unlink()


def await_event(process, log, predicate):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and process.poll() is None:
        if predicate(log.read_text()):
            return
        time.sleep(0.05)
    raise AssertionError(f"Expected migration event missing:\n{log.read_text()}")


def check_cold_starts(source, directory, output):
    env = profile(directory)
    config, cache, state = (directory / name for name in ("config", "cache", "state"))
    emoji = cache / "emoji_usage.json"
    network = cache / "network_stats.json"
    launcher = cache / "launcher_app_usage.json"
    ledger = state / "migration-effects.json"
    network.write_text("legacy")
    launcher.write_text("legacy")
    for start in (1, 2):
        log = output / f"cold-{start}.log"
        with cold_start(source, directory, env, log) as process:
            await_event(process, log, lambda text: "MIGRATION_SETTINGS_READY" in text and (
                not emoji.exists() or "Migration effects completed" in text))
            assert emoji.exists(), "Legacy Settings startup deleted the current emoji_usage.json"
            assert emoji.read_bytes() == EMOJI
            assert (config / "settings.json").read_bytes() == LEGACY
            assert json.loads(ledger.read_bytes())["completed"] == EFFECT_IDS
            assert not (config / "migration-effects.json").exists()
            if start == 1:
                assert not network.exists() and not launcher.exists() and not (config / "pam").exists()
                network.write_text("new network usage")
                launcher.write_text("new launcher usage")
            else:
                assert network.read_text() == "new network usage"
                assert launcher.read_text() == "new launcher usage"
    print("PASS cold starts: all six effects recorded once; retained Settings and emoji bytes preserved")


def write_fixture(path, rows):
    temp = path.with_suffix(".new")
    temp.write_text(json.dumps(rows))
    temp.replace(path)


def check_retry(source, directory, output):
    env = profile(directory)
    config, cache, state = (directory / name for name in ("config", "cache", "state"))
    scheme = config / "colorschemes/Sample/Sample.json"
    scheme.parent.mkdir(parents=True)
    authored = b'{"dark":{"mPrimary":"#abcdef"}}'
    scheme.write_bytes(authored)
    fixture = Path(env["ATMOSPHERA_COLORSCHEME_MIGRATION_FIXTURE"])
    write_fixture(fixture, {REGISTRY: {"body": "<html>maintenance</html>"}})
    network = cache / "network_stats.json"
    network.write_text("legacy")
    ledger = state / "migration-effects.json"
    log = output / "transient.log"
    with cold_start(source, directory, env, log) as process:
        await_event(process, log, lambda text: "Migration effects retrying" in text)
        assert json.loads(ledger.read_bytes())["completed"] == EFFECT_IDS[:-1]
        assert scheme.read_bytes() == authored and not network.exists()
        network.write_text("fresh data after first attempt")
        write_fixture(fixture, {
            REGISTRY: {"json": {"themes": [{"name": "Sample", "path": "Sample"}]}},
            REGISTRY.replace("registry.json", "Sample/Sample.json"): {
                "json": {"dark": {"mPrimary": "#123456", "terminal": {
                    "foreground": "#ffffff", "background": "#000000",
                }}}},
        })
        await_event(process, log, lambda text: "Migration effects completed" in text)
        assert json.loads(ledger.read_bytes())["completed"] == EFFECT_IDS
        assert network.read_text() == "fresh data after first attempt"
        merged = json.loads(scheme.read_bytes())
        assert merged["dark"]["mPrimary"] == "#abcdef"
        assert merged["dark"]["terminal"]["foreground"] == "#ffffff"
    print("PASS broken reply: real Settings owner retried without replaying completed effects")


def check_queue(source, directory, output):
    env = profile(directory)
    probe = source / "migration-queue-probe.qml"
    with probe.open("x") as stream:
        stream.write(QUEUE_PROBE)
    try:
        log = output / "queue.log"
        with log.open("w") as stream:
            result = subprocess.run(["dbus-run-session", "--", "qs", "--no-color", "-p", str(probe)],
                                    env=env, stdout=stream, stderr=subprocess.STDOUT, timeout=15)
        assert result.returncode == 0 and "MIGRATION_QUEUE_PASS" in log.read_text(), log.read_text()
    finally:
        probe.unlink()
    print("PASS queue units: deduplication, ownership, retry, capped backoff, and retirement")


def check_hung_start(source, directory, output):
    env = profile(directory)
    network = directory / "cache/network_stats.json"
    network.write_text("legacy")
    hung = directory / "hung"
    python = directory / "bin/python3"
    python.parent.mkdir()
    python.write_text(HANGING_PYTHON)
    python.chmod(0o755)
    env.update(PATH=f"{python.parent}:{env['PATH']}", MIGRATION_HUNG=str(hung),
               MIGRATION_PYTHON=sys.executable, QT_QPA_PLATFORM="offscreen")
    probe = source / "migration-hung-probe.qml"
    with probe.open("x") as stream:
        stream.write(HUNG_PROBE)
    log = output / "hung.log"
    try:
        with log.open("w") as stream:
            result = subprocess.run(["dbus-run-session", "--", "timeout", "--kill-after=2", "30",
                                     "qs", "--no-color", "-p", str(probe)],
                                    env=env, stdout=stream, stderr=subprocess.STDOUT, timeout=40)
    finally:
        probe.unlink()
    outcomes = [line.split("MIGRATION_OUTCOME ")[1].split()[0] for line in log.read_text().splitlines()
                if "MIGRATION_OUTCOME " in line]
    left = Path("/proc", hung.read_text().strip()).exists()
    if left:
        os.kill(int(hung.read_text()), signal.SIGKILL)
    assert result.returncode == 0 and outcomes[0] == "retry" and outcomes[-1] == "complete", (outcomes, log.read_text())
    assert not left, "The hung worker was left running"
    assert not network.exists()
    print("PASS hung start: a worker that never ran was ended and its effect repeated")


def run_worker(source, env, versions, expected=0):
    command = ["python3", "-B", str(source / "Scripts/python/src/settings/migration_effects.py")]
    request = {name: env[key] for name, key in [
        ("stateDir", "ATMOSPHERA_STATE_DIR"), ("configDir", "ATMOSPHERA_CONFIG_DIR"),
        ("cacheDir", "ATMOSPHERA_CACHE_DIR"),
    ]}
    request["effects"] = [
        {"effectId": f"settings-migration-{version}", "version": version, "action": EFFECTS[version]}
        for version in versions
    ]
    result = subprocess.run(command, input=json.dumps(request), capture_output=True,
                            text=True, env=env, timeout=15)
    assert result.returncode == expected, (result.returncode, result.stdout, result.stderr)
    return json.loads(result.stdout)


def check_file_effects(source, directory):
    env = profile(directory / "space 'quote' $money `ticks`")
    config, cache, state = (Path(env[f"ATMOSPHERA_{name}_DIR"]) for name in ("CONFIG", "CACHE", "STATE"))
    pam = config / "pam"
    generated = pam / "password.conf"
    ledger = state / "migration-effects.json"
    assert run_worker(source, env, (36, 44))["status"] == "complete"
    assert not pam.exists()

    pam.mkdir()
    generated.write_bytes(PAM)
    result = run_worker(source, env, (49, 47, 46, 44))
    assert [row["effectId"] for row in result["effects"]] == EFFECT_IDS[1:5]
    assert not pam.exists()
    assert json.loads(ledger.read_bytes())["completed"] == EFFECT_IDS[:-1]

    for case in ("extra", "custom", "linked-file", "linked-directory"):
        trial = directory / case
        trial_env = profile(trial)
        pam = trial / "config/pam"
        target = trial / "elsewhere"
        target.mkdir()
        secret = target / "password.conf"
        secret.write_bytes(PAM)
        if case == "linked-directory":
            pam.symlink_to(target, target_is_directory=True)
        else:
            pam.mkdir()
            if case == "linked-file":
                (pam / "password.conf").symlink_to(secret)
            elif case == "custom":
                (pam / "password.conf").write_text("custom PAM stack\n")
            else:
                (pam / "password.conf").write_bytes(PAM)
                (pam / "foreign").write_text("keep")
        network = trial / "cache/network_stats.json"
        network.symlink_to(secret)
        launcher = trial / "cache/launcher_app_usage.json"
        launcher.mkdir()
        run_worker(source, trial_env, (46, 47, 49))
        assert secret.read_bytes() == PAM and network.is_symlink() and launcher.is_dir()
        if case == "extra":
            assert (pam / "foreign").read_text() == "keep" and not (pam / "password.conf").exists()
        elif case == "custom":
            assert (pam / "password.conf").read_text() == "custom PAM stack\n"
        else:
            assert (pam if case == "linked-directory" else pam / "password.conf").is_symlink()

    cache_file = cache / "network_stats.json"
    cache_file.write_text("retain after corrupted ledger")
    ledger.write_text("{broken\n")
    assert run_worker(source, env, (47,), expected=2)["status"] == "invalid"
    assert cache_file.read_text() == "retain after corrupted ledger" and ledger.read_text() == "{broken\n"
    print("PASS worker order, special-character paths, exact PAM cleanup, type fences, and corrupt ledger")


def check_shared_ledger(source, directory):
    env = profile(directory)
    config, cache, state = (directory / leaf for leaf in ("config", "cache", "state"))
    network = cache / "network_stats.json"
    network.write_text("legacy")
    config.chmod(0o500)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(run_worker, source, env, (36, 44, 47, 56)) for _ in range(2)]
            statuses = [tuple(row["status"] for row in future.result()["effects"]) for future in futures]
    finally:
        config.chmod(0o700)
    assert sorted(statuses) == [("already-completed",) * 4, ("completed",) * 4]
    assert not network.exists()
    assert json.loads((state / "migration-effects.json").read_bytes())["completed"] == [
        f"settings-migration-{version}" for version in (36, 44, 47, 56)]
    print("PASS shared ledger: concurrent workers serialized with a read-only config directory")


def check_retirement(source, directory, output):
    env = profile(directory)
    started = directory / "palette-pid"
    palette = source / "Scripts/python/src/theming/migrate-colorschemes.py"
    original = palette.read_bytes()
    palette.write_text(
        "import os, signal\n"
        "from pathlib import Path\n"
        f"Path({str(started)!r}).write_text(str(os.getpid()))\n"
        "signal.pause()\n"
    )
    guard = None
    log = output / "retirement.log"
    try:
        with cold_start(source, directory, env, log) as process:
            await_event(process, log, lambda _text: started.exists() and started.stat().st_size > 0)
            guard = os.pidfd_open(int(started.read_text()))
        with select.epoll() as waiter:
            waiter.register(guard, select.EPOLLIN)
            assert waiter.poll(5), "Palette subprocess remained alive after its Settings owner exited"
    finally:
        palette.write_bytes(original)
        if guard is not None:
            try:
                signal.pidfd_send_signal(guard, signal.SIGKILL)
            except ProcessLookupError:
                pass
            os.close(guard)
    print("PASS retirement: quitting Settings ended its blocked palette subprocess")


def load_worker(source):
    worker_path = source / "Scripts/python/src/settings/migration_effects.py"
    spec = importlib.util.spec_from_file_location("migration_effects_worker", worker_path)
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    return worker


def check_new_state_folder(source, directory):
    profile(directory)
    worker = load_worker(source)
    network = directory / "cache/network_stats.json"
    network.write_text("legacy")
    base = directory / "xdg-state"
    state = base / "new/deeper"
    ledger = state / "migration-effects.json"
    request = (state, directory / "config", directory / "cache", [(47, EFFECT_IDS[3])])
    real_fsync = os.fsync
    synced = []

    def record(fd):
        target = Path(os.readlink(f"/proc/self/fd/{fd}"))
        if target == base and fail:
            raise OSError(errno.EIO, "fixture directory sync failure")
        synced.append(target)
        real_fsync(fd)

    with patch.object(worker.os, "fsync", side_effect=record):
        fail = True
        try:
            status = worker.apply_effects(*request, [])
        except OSError:
            status = "retry"
        assert status == "retry" and network.exists() and not ledger.exists(), "went on in a folder that can be lost"
        fail = False
        synced.clear()
        assert worker.apply_effects(*request, []) == "complete"
        assert {base, base / "new"} <= set(synced[:synced.index(directory / "cache")]), synced
        assert not network.exists() and json.loads(ledger.read_bytes())["completed"] == EFFECT_IDS[3:4]
        synced.clear()
        network.write_text("new network usage")
        assert worker.apply_effects(*request, []) == "complete"
        assert network.read_text() == "new network usage" and base not in synced
    shut = directory / "shut"
    (shut / "inner").mkdir(parents=True)
    shut.chmod(0o300)
    try:
        worker.persist_new_folders(shut / "inner")
    finally:
        shut.chmod(0o700)
    print("PASS new state folder: its entries are synced before the first effect, and once")


def check_durability(source, directory):
    env = profile(directory)
    worker = load_worker(source)
    config, cache, state = (directory / leaf for leaf in ("config", "cache", "state"))
    request = (state, config, cache)
    ledger = state / "migration-effects.json"
    jobs = list(zip((47, 49), EFFECT_IDS[3:5]))
    network = cache / "network_stats.json"
    launcher = cache / "launcher_app_usage.json"
    network.write_text("legacy")
    launcher.write_text("legacy")
    real_fsync = os.fsync

    def fault_at(directory, success):
        def record(fd):
            target = Path(os.readlink(f"/proc/self/fd/{fd}"))
            if target == directory:
                raise OSError(errno.EIO, "fixture directory sync failure")
            if success is not None:
                success.append(target)
            real_fsync(fd)
        return record

    with patch.object(worker.os, "fsync", side_effect=fault_at(cache, None)):
        assert worker.apply_effects(*request, jobs[:1], []) == "retry", "effect dir failure was acknowledged"
    assert not network.exists() and not ledger.exists()

    synced = []
    with patch.object(worker.os, "fsync", side_effect=fault_at(state, synced)):
        assert worker.apply_effects(*request, jobs, []) == "retry"
        assert cache in synced, "retry did not resync an already-absent cache entry"
        assert json.loads(ledger.read_bytes())["completed"] == EFFECT_IDS[3:4]
        assert launcher.exists(), "continued after ledger publication failed"
        payload = {"stateDir": str(state), "configDir": str(config), "cacheDir": str(cache),
                   "effects": [{"effectId": EFFECT_IDS[3], "version": 47, "action": EFFECTS[47]}]}
        receipt = StringIO()
        with patch.object(worker.sys, "stdin", StringIO(json.dumps(payload))), redirect_stdout(receipt):
            assert worker.main() == 1, "acknowledged an unsynced ledger"
        assert json.loads(receipt.getvalue())["status"] == "retry"
    assert launcher.exists()
    assert run_worker(source, env, (47, 49))["status"] == "complete"
    assert not launcher.exists() and json.loads(ledger.read_bytes())["completed"] == EFFECT_IDS[3:5]

    pam = config / "pam"
    pam.mkdir()
    (pam / "password.conf").write_bytes(PAM)
    synced.clear()
    with patch.object(worker.os, "fsync", side_effect=fault_at(None, synced)):
        assert worker.apply_effects(*request, [(46, EFFECT_IDS[2])], []) == "complete"
    assert synced.index(pam) < synced.index(config) < len(synced) - 1 and synced[-1] == state
    assert not pam.exists()
    print("PASS durability: effect directories settle before ledger acknowledgement and retry")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    tmp = Path(os.environ["TMPDIR"])
    require_disk_backed_paths(tmp, args.source, args.output)
    args.output.mkdir(parents=True)
    # Quickshell's private IPC socket is subject to AF_UNIX's path limit.
    with TemporaryDirectory(prefix="m-", dir=tmp) as directory:
        source = args.source.resolve()
        work = Path(directory)
        check_cold_starts(source, work / "cold", args.output)
        check_retry(source, work / "retry", args.output)
        check_queue(source, work / "queue", args.output)
        check_hung_start(source, work / "hung", args.output)
        check_new_state_folder(source, work / "folder")
        check_file_effects(source, work / "worker")
        check_shared_ledger(source, work / "shared")
        check_retirement(source, work / "retire", args.output)
        check_durability(source, work / "durability")


if __name__ == "__main__":
    main()
