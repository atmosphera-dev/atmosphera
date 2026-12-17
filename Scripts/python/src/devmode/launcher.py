"""Launch the installed shell or supervise a DevMode startup through readiness."""

from datetime import datetime, timezone
from enum import Enum, auto
import os
import re
import selectors
import signal
import subprocess
import sys
from threading import Event, Lock, Thread
import time

from .controller import SHELL_OWNER, owner_property, pin_supervisor, shell_owner
from .overlay import ensure_mount_active, stop_mount_best_effort, systemd_available
from .paths import SOURCE_DIR, devmode_paths, resolve_system_shell_dir
from .state import (clear_supervisor, load_intent, load_safemode, save_intent, save_safemode,
                    save_supervisor, transaction)


LOG_LIMIT = 64 * 1024
ELECTION_TIMEOUT = 25
INITIALIZATION_TIMEOUT = 30
STABILITY_WINDOW = 5


class Outcome(Enum):
    WAIT = auto()
    READY = auto()
    DUPLICATE = auto()
    INTENTIONAL_STOP = auto()
    INFRASTRUCTURE_ERROR = auto()
    COMPETING_OWNER = auto()
    ELECTION_TIMEOUT = auto()
    CLEAN_EXIT = auto()
    FAILED_START = auto()
    INITIALIZATION_HUNG = auto()
    CRASH_LOOP = auto()


def classify_startup_outcome(*, duplicate=False, intentional=False, bus_available=True,
                             unconfirmed_starts=0, exit_code=None, elected=False,
                             election_expired=False, initialization_expired=False, stable=False,
                             competing_owner=False):
    if intentional:
        return Outcome.INTENTIONAL_STOP
    if duplicate:
        return Outcome.DUPLICATE
    if not bus_available:
        return Outcome.INFRASTRUCTURE_ERROR
    if unconfirmed_starts >= 2:
        return Outcome.CRASH_LOOP
    if competing_owner and (election_expired or exit_code is not None):
        return Outcome.COMPETING_OWNER
    if exit_code is not None:
        return Outcome.FAILED_START if exit_code else Outcome.CLEAN_EXIT
    if stable:
        return Outcome.READY
    if elected and initialization_expired:
        return Outcome.INITIALIZATION_HUNG
    if not elected and election_expired:
        return Outcome.ELECTION_TIMEOUT
    return Outcome.WAIT


def log(message):
    print(f"atmosphera-launch: {message}", file=sys.stderr, flush=True)


def error_summary(tail):
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", tail.decode("utf-8", "replace"))
    lines = ["".join(char for char in line if char.isprintable() or char == "\t").strip()
             for line in text.splitlines()]
    lines = [line for line in lines if line]
    priority = [line for line in lines if re.search(
        r"Failed to load configuration|QML|ERROR|\.qml[\[\]:]", line, re.IGNORECASE)]
    return "\n".join((priority or lines)[-25:])[-8192:]


class ChildOutput:
    """Drain both streams even while readiness calls are waiting on D-Bus."""

    def __init__(self, child):
        self.tail = bytearray()
        self.lock = Lock()
        self.stop = Event()
        self.thread = Thread(target=self.drain, args=(child,), daemon=True)
        self.thread.start()

    def drain(self, child):
        with selectors.DefaultSelector() as selector:
            selector.register(child.stdout, selectors.EVENT_READ, sys.stdout.fileno())
            selector.register(child.stderr, selectors.EVENT_READ, sys.stderr.fileno())
            while selector.get_map():
                events = selector.select(0.1)
                if not events and self.stop.is_set():
                    return
                for key, _ in events:
                    chunk = os.read(key.fd, 8192)
                    if not chunk:
                        selector.unregister(key.fd)
                        continue
                    with self.lock:
                        self.tail.extend(chunk)
                        del self.tail[:-LOG_LIMIT]
                    try:
                        os.write(key.data, chunk)
                    except BrokenPipeError:
                        pass

    def finish(self):
        # Quickshell's crash reporter can keep a pipe open after qs has exited.
        self.stop.set()
        self.thread.join(1)
        with self.lock:
            return error_summary(bytes(self.tail))


class Supervisor:
    def __init__(self):
        self.child = None
        self.stop_signal = None

    def signal(self, signum, _frame):
        self.stop_signal = signum
        if self.child is not None:
            self.child.send_signal(signum)

    def spawn(self, command, env):
        self.child = subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if self.stop_signal is not None:
            self.child.send_signal(self.stop_signal)
        return self.child

    def terminate(self):
        child = self.child
        if child.poll() is None:
            child.terminate()
        try:
            return child.wait(3)
        except subprocess.TimeoutExpired:
            child.kill()
            return child.wait()


def shell_environment(lower, devmode):
    env = dict(os.environ, ATMOSPHERA_DEVMODE="1" if devmode else "0",
               ATMOSPHERA_SYSTEM_SHELL_DIR=str(lower))
    if devmode:
        env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def observe_startup(supervisor, config_file):
    child = supervisor.child
    election_deadline = time.monotonic() + ELECTION_TIMEOUT
    elected = None
    initialized_at = None
    stable_since = None
    while True:
        now = time.monotonic()
        try:
            current = shell_owner.owner()
        except shell_owner.OwnerLookupError:
            return classify_startup_outcome(bus_available=False, intentional=supervisor.stop_signal is not None)
        if current and current[1] == child.pid and owner_property(current[0], "ConfigPath") == str(config_file):
            if elected != current:
                elected = current
                initialized_at = now
                stable_since = None
            if owner_property(current[0], "IpcReady") == "true":
                if stable_since is None:
                    stable_since = now
            else:
                stable_since = None
        elif elected is not None:
            elected = None
            stable_since = None
            election_deadline = now + ELECTION_TIMEOUT
        outcome = classify_startup_outcome(
            intentional=supervisor.stop_signal is not None, elected=elected is not None,
            competing_owner=current is not None and current[1] != child.pid,
            exit_code=child.poll(), election_expired=now >= election_deadline,
            initialization_expired=stable_since is None and initialized_at is not None
            and now >= initialized_at + INITIALIZATION_TIMEOUT,
            stable=stable_since is not None and now >= stable_since + STABILITY_WINDOW)
        if outcome is not Outcome.WAIT:
            return outcome
        time.sleep(0.15)


def stop_for_infrastructure(supervisor, paths, outcome):
    supervisor.terminate()
    with transaction(paths.lock_file):
        record = load_safemode(paths)
        save_safemode(paths, {**record, "unconfirmedStarts": max(0, record["unconfirmedStarts"] - 1)})
    if outcome is Outcome.INTENTIONAL_STOP or outcome is Outcome.CLEAN_EXIT:
        return 0
    if outcome is Outcome.COMPETING_OWNER:
        log("Another shell owns the session D-Bus name. DevMode intent was preserved.")
    else:
        log("The session D-Bus is unavailable. DevMode intent was preserved.")
    return 1


def enter_safe_mode(paths, reason, error, manager):
    log(f"Starting the system shell in Safe Mode: {reason}\n{error}".strip())
    with transaction(paths.lock_file):
        record = load_safemode(paths)
        record.update(active=True, reason=reason, errorText=error,
                      timestamp=datetime.now(timezone.utc).isoformat(), unconfirmedStarts=0,
                      mountBusy=False)
        save_safemode(paths, record)
        save_intent(paths, {**load_intent(paths), "enabled": False})
    try:
        ok, busy, detail = stop_mount_best_effort(paths, manager)
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as unmount_error:
        ok, busy, detail = False, False, str(unmount_error)
    if not ok:
        log(f"Overlay left mounted: {detail}")
    if busy:
        with transaction(paths.lock_file):
            save_safemode(paths, {**load_safemode(paths), "mountBusy": True})


def exec_system_shell(lower, extra_args):
    os.execvpe("qs", ["qs", "-n", "-p", str(lower / "shell.qml"), *extra_args],
               shell_environment(lower, False))


def supervise_startup(paths, lower, extra_args, manager, supervisor):
    with transaction(paths.lock_file):
        record = load_safemode(paths)
    if classify_startup_outcome(unconfirmed_starts=record["unconfirmedStarts"]) is Outcome.CRASH_LOOP:
        return "crash-loop", "Two DevMode launches ended before startup could be confirmed."
    try:
        ensure_mount_active(paths, lower, manager)
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        return "overlay-mount-failed", str(error)
    if supervisor.stop_signal is not None:
        return 0
    with transaction(paths.lock_file):
        if not load_intent(paths)["enabled"]:
            return None
        record = load_safemode(paths)
        save_safemode(paths, {**record, "unconfirmedStarts": record["unconfirmedStarts"] + 1})
    config_file = paths.merged / "shell.qml"
    # The supervisor owns qs; only the system-shell route forwards daemonization.
    arguments = [arg for arg in extra_args if arg not in ("-d", "--daemonize")]
    child = supervisor.spawn(["qs", "-n", "-p", str(config_file), "--no-color", *arguments],
                             shell_environment(lower, True))
    output = ChildOutput(child)
    try:
        outcome = observe_startup(supervisor, config_file)
        if outcome is Outcome.READY:
            with transaction(paths.lock_file):
                record = load_safemode(paths)
                save_safemode(paths, {**record, "unconfirmedStarts": 0, "active": False, "errorText": ""})
            status = child.wait()
            return 0 if supervisor.stop_signal is not None else status if status >= 0 else 128 - status
        if outcome in {Outcome.INITIALIZATION_HUNG, Outcome.ELECTION_TIMEOUT, Outcome.FAILED_START}:
            status = supervisor.terminate()
            summary = output.finish()
            if outcome is Outcome.INITIALIZATION_HUNG:
                return "initialization-timeout", summary or "The elected shell never reported IpcReady."
            if outcome is Outcome.ELECTION_TIMEOUT:
                return "election-timeout", summary or "The shell did not acquire its D-Bus name."
            return "startup-failed", summary or f"Quickshell exited with status {status} before readiness."
        return stop_for_infrastructure(supervisor, paths, outcome)
    finally:
        output.finish()
        child.stdout.close()
        child.stderr.close()


def prepare_shell(supervisor):
    prepare = subprocess.run([sys.executable, "-B", SHELL_OWNER, "prepare"],
                             stdout=subprocess.PIPE, text=True, timeout=60)
    if supervisor.stop_signal is not None:
        return 0
    if prepare.returncode:
        log("Could not prepare the session bus owner. DevMode intent was preserved.")
        return 1
    if classify_startup_outcome(duplicate=bool(prepare.stdout.strip())) is Outcome.DUPLICATE:
        print(f"Atmosphera is already running (PID {prepare.stdout.strip()}).")
        return 0
    return None


def start_devmode(paths, lower, extra_args, manager, supervisor):
    with transaction(paths.lock_file):
        existing = pin_supervisor(paths)
        if existing is not None:
            existing.close()
            print("Atmosphera is already running or starting in DevMode.")
            return 0
        if not load_intent(paths)["enabled"]:
            return None
        pid = os.getpid()
        save_supervisor(paths, {"pid": pid, "processStart": shell_owner.start_time(pid)})
    try:
        prepared = prepare_shell(supervisor)
        if prepared is not None:
            return prepared
        result = supervise_startup(paths, lower, extra_args, manager, supervisor)
        if supervisor.stop_signal is not None:
            return 0
        if isinstance(result, tuple):
            reason, error = result
            enter_safe_mode(paths, reason, error, manager)
            return None
        return result
    finally:
        with transaction(paths.lock_file):
            clear_supervisor(paths)


def launch_managed_shell(extra_args):
    supervisor = Supervisor()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, supervisor.signal)
    lower = resolve_system_shell_dir(fallback_script_dir=SOURCE_DIR)
    paths = devmode_paths()
    if load_intent(paths)["enabled"]:
        manager = systemd_available()
        result = start_devmode(paths, lower, extra_args, manager, supervisor)
    else:
        result = prepare_shell(supervisor)
    if result is not None:
        return result
    if supervisor.stop_signal is None:
        exec_system_shell(lower, extra_args)
    return 0


def main():
    try:
        return launch_managed_shell(sys.argv[1:])
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        log(str(error))
        return 1
