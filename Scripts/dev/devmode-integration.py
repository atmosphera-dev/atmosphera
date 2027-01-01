#!/usr/bin/env python3
"""Exercise DevMode in a disposable Niri VM with an idle Atmosphera user bus.

Run from an archived checkout with disk-backed TMPDIR. Uses sudo only to
stage and simulate package changes in a private, root-owned system prefix.
The run directory contains receipts and the unmodified full-size screenshot.
"""

import argparse
from contextlib import contextmanager
from datetime import datetime
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import time

from fixture_profile import without_shell_overrides


SOURCE = Path(__file__).resolve().parents[2]
SHELL = "atmosphera.service"
MOUNT = "atmosphera-devmode-mount.service"
SESSION = "atmosphera-devmode-integration-session.service"
BUS_NAME = "app.atmosphera.Shell"
BUS_PATH = "/app/atmosphera/Shell"
BUS_IFACE = "app.atmosphera.Shell1"
DBUS = ("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus")
BROKEN_QML = "import QtQuick\nItem { width: ] }\n"

# These observe production properties and signals. Neither probe changes a
# production owner or runs in the system shell used for Safe Mode.
IDENTITY_PROBE = """\
//@ pragma ShellId app.atmosphera.DevModeIntegrationIdentity
import QtQuick
import Quickshell
import qs.Commons
import qs.Services.Plugins

ShellRoot {
  Component.onCompleted: {
    console.log("DEVMODE_IDENTITY " + JSON.stringify({
      localDiskSource: Settings.store.localDiskSource,
      builtinSourceUrl: Registry.builtinSourceUrl
    }));
    Qt.callLater(Qt.quit);
  }
}
"""

RELOAD_PROBE = """\
import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Services.Plugins
import qs.Services.System
import qs.Services.UI

Scope {
  id: probe
  property int failures: 0
  property int toasts: 0

  Connections {
    target: Quickshell
    function onReloadFailed(errorString) { probe.failures++; }
  }
  Connections {
    target: ToastService
    function onNotify(title) {
      if (title === "Shell reload failed")
        probe.toasts++;
    }
  }
  IpcHandler {
    target: "devmodeIntegration"
    function state(): string {
      return JSON.stringify({
        localDiskSource: Settings.store.localDiskSource,
        builtinSourceUrl: Registry.builtinSourceUrl,
        failures: probe.failures,
        toasts: probe.toasts,
        error: DevModeService.lastReloadError
      });
    }
  }
}
"""


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run(*command, env=None, check=True, input_text=None):
    result = subprocess.run(command, env=env, input=input_text, capture_output=True,
                            text=True, errors="replace", timeout=65)
    if check and result.returncode:
        raise RuntimeError(f"{shlex.join(map(str, command))}: exit {result.returncode}\n"
                           f"{result.stdout}{result.stderr}")
    return result


def wait_for(description, probe):
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        if result := probe():
            return result
        time.sleep(0.15)
    raise RuntimeError(f"Could not observe {description}")


def userctl(*args, check=True):
    return run("systemctl", "--user", *args, check=check).stdout.strip()


def bus(*args):
    return run("busctl", "--user", "--timeout=1", *args, check=False).stdout.strip()


def ready_owner(config):
    owner = shlex.split(bus("call", *DBUS, "GetNameOwner", "s", BUS_NAME))
    if len(owner) != 2:
        return None
    name = owner[1]
    path = shlex.split(bus("get-property", name, BUS_PATH, BUS_IFACE, "ConfigPath"))
    if path == ["s", str(config)] and bus("get-property", name, BUS_PATH, BUS_IFACE, "IpcReady") == "b true":
        return int(bus("call", *DBUS, "GetConnectionUnixProcessID", "s", name).split()[1])
    return None


def configure_environment(root, lower):
    session = dict(line.split("=", 1) for line in userctl("show-environment").splitlines() if "=" in line)
    session_runtime = Path(f"/run/user/{os.getuid()}")
    env = {}
    for key, dirname in (("HOME", "h"), ("XDG_RUNTIME_DIR", "r"), ("XDG_CONFIG_HOME", "c"),
                         ("XDG_DATA_HOME", "d"), ("XDG_CACHE_HOME", "k"), ("XDG_STATE_HOME", "s")):
        directory = root / dirname
        directory.mkdir(mode=0o700)
        env[key] = str(directory)
    # systemctl --user opens the manager's private socket under XDG_RUNTIME_DIR.
    # Keep Quickshell's per-run sockets isolated while preserving that route.
    runtime_systemd = Path(env["XDG_RUNTIME_DIR"]) / "systemd"
    runtime_systemd.mkdir()
    (runtime_systemd / "private").symlink_to(session_runtime / "systemd/private")
    for key in ("TMPDIR", "TMP", "TEMP"):
        env[key] = os.environ["TMPDIR"]
    for key in ("DBUS_SESSION_BUS_ADDRESS", "NIRI_SOCKET", "XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE"):
        env[key] = session[key]
    env.update(
        WAYLAND_DISPLAY=str(session_runtime / session["WAYLAND_DISPLAY"]),
        XDG_CONFIG_DIRS=str(lower.parents[1]),
        ATMOSPHERA_SYSTEM_SHELL_DIR=str(lower),
        ATMOSPHERA_STATE_DIR=str(root / "s/atmosphera"),
        PYTHONDONTWRITEBYTECODE="1",
        QML_DISABLE_DISK_CACHE="1",
        QT_QPA_PLATFORM="wayland",
        QT_LINUX_ACCESSIBILITY_ALWAYS_ON="1",
        QT_FORCE_STDERR_LOGGING="1",
        LANG="en_US.UTF-8",
        LC_ALL="en_US.UTF-8",
    )
    return env


@contextmanager
def matching_manager_profile(env):
    # The controller checks the manager's defaults before restarting its shell.
    keys = ("XDG_DATA_HOME", "XDG_RUNTIME_DIR", "ATMOSPHERA_SYSTEM_SHELL_DIR", "ATMOSPHERA_STATE_DIR")
    previous = dict(assignment.split("=", 1) for assignment in shlex.split(userctl("show-environment")))
    userctl("set-environment", *(f"{key}={env[key]}" for key in keys))
    try:
        yield
    finally:
        if restore := [f"{key}={previous[key]}" for key in keys if key in previous]:
            userctl("set-environment", *restore)
        if unset := [key for key in keys if key not in previous]:
            userctl("unset-environment", *unset)


class Integration:
    def __init__(self, root):
        self.root = root
        self.lower = root / "system/quickshell/atmosphera"
        self.lower.parent.mkdir(parents=True)
        run("sudo", "-n", "cp", "-a", "--no-preserve=ownership", SOURCE, self.lower)
        self.env = configure_environment(root, self.lower)
        self.cli = self.lower / "Scripts/bash/atmosphera"
        self.launcher = self.cli.with_name("atmosphera-launch")
        self.state = root / "s/atmosphera/devmode"
        self.data = root / "d/atmosphera/devmode"
        self.upper = self.data / "upper"
        self.merged = self.data / "merged"
        self.mount_json = root / "r/atmosphera/devmode/mount.json"
        self.modified = "VERSION"
        self.deleted = "Configs/niri/atmosphera-i18n.kdl"
        self.added = "devmode-example.txt"
        self.installed_later = "devmode-installed-later.txt"
        self.original = (self.lower / self.modified).read_text()
        self.runtime_units = Path(f"/run/user/{os.getuid()}/systemd/user")
        self.nested = "Configs/devmode-opacity-probe"
        run("sudo", "-n", "install", "-d", self.lower / self.nested / "branch/deeper",
            self.lower / self.nested / "empty")
        for relative in ("branch/deeper/inherited", "branch/deeper/unrelated", "empty/hidden"):
            run("sudo", "-n", "tee", self.lower / self.nested / relative, input_text=f"{relative}\n")

    def remove_unit_link(self, location):
        link = self.runtime_units / location.name
        if link.is_symlink() and link.resolve() == location:
            link.unlink()

    def stop_transient_mount(self):
        if self.mount_json.is_file():
            unit = json.loads(self.mount_json.read_text()).get("unit", "")
            if unit.startswith("atmosphera-devmode-mount-") and unit.endswith(".service"):
                if userctl("show", "-p", "LoadState", "--value", unit) != "not-found":
                    userctl("stop", unit)

    def collect_service_journal(self, since):
        journal = run("journalctl", "--user", "--since", since, "-u", SHELL, "-u", MOUNT,
                      "-u", "atmosphera-devmode-mount-*", "-u", "atmosphera-devmode-op-*",
                      "--no-pager", "-o", "short-precise", check=False)
        (self.root / "service-journal.log").write_text(journal.stdout + journal.stderr)

    def unmount_overlay(self):
        if self.merged.is_mount():
            run("fusermount3", "-u", self.merged)

    def assert_idle_bus(self):
        require(bus("call", *DBUS, "NameHasOwner", "s", BUS_NAME) == "b false",
                "The integration shell still owns the bus name")

    @contextmanager
    def services(self):
        run("systemctl", "--user", "show-environment", env={**without_shell_overrides(), **self.env})
        require(bus("call", *DBUS, "NameHasOwner", "s", BUS_NAME) == "b false",
                "Atmosphera already has an owner, or the session bus is unavailable")
        for unit in (SHELL, MOUNT, SESSION):
            require(userctl("show", "-p", "LoadState", "--value", unit) == "not-found",
                    f"The disposable guest already has {unit}")
        units = self.root / "units"
        units.mkdir()
        environment = units / "environment"
        environment.write_text("".join(f"{key}={json.dumps(value)}\n" for key, value in self.env.items()))
        linked = []
        started_session = False
        since = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            for unit in (MOUNT, SHELL):
                source = SOURCE / "Scripts/systemd" / unit
                content = source.read_text().replace("/etc/xdg/quickshell/atmosphera", str(self.lower))
                # Keep the installed unit's activation and lifecycle; supply
                # only the isolated environment and relocated install prefix.
                location = units / unit
                location.write_text(content.replace("[Service]\n",
                                                    f"[Service]\nEnvironmentFile={environment}\n"))
                userctl("link", "--runtime", location)
                linked.append(location)
            if userctl("is-active", "graphical-session.target", check=False) != "active":
                run("systemd-run", "--user", "--collect", f"--unit={SESSION}",
                    "--property=Wants=graphical-session.target", "/usr/bin/sleep", "infinity")
                started_session = True
                wait_for("active graphical-session.target",
                         lambda: userctl("is-active", "graphical-session.target", check=False) == "active")
            yield
        finally:
            primary_failure = sys.exc_info()[1]
            failures = []

            def attempt(description, operation):
                try:
                    operation()
                except Exception as error:
                    error.add_note(description)
                    failures.append(error)
                    print(f"Cleanup ({description}): {error}", file=sys.stderr, flush=True)

            if any(location.name == SHELL for location in linked):
                attempt("stop shell", lambda: userctl("stop", SHELL))
            attempt("unmount overlay", self.unmount_overlay)
            attempt("stop transient overlay unit", self.stop_transient_mount)
            if any(location.name == MOUNT for location in linked):
                attempt("stop static overlay unit", lambda: userctl("stop", MOUNT))
            if started_session:
                attempt("stop integration session", lambda: userctl("stop", SESSION))
            attempt("collect service journal", lambda: self.collect_service_journal(since))
            for location in linked:
                attempt(f"remove {location.name} link", lambda: self.remove_unit_link(location))
            attempt("reload user manager", lambda: userctl("daemon-reload"))
            attempt("verify idle bus", self.assert_idle_bus)
            if failures and primary_failure is None:
                raise ExceptionGroup("DevMode integration cleanup failed", failures)

    def command(self, *args, check=True):
        return run(self.cli, *args, env={**without_shell_overrides(), **self.env}, check=check)

    def dev(self, *args, check=True):
        return self.command("dev", *args, check=check)

    def status(self):
        return json.loads(self.dev("status", "--json").stdout)

    def wait_shell(self, devmode):
        config = (self.merged if devmode else self.lower) / "shell.qml"
        pid = wait_for(f"IpcReady on {config}", lambda: ready_owner(config))
        status = self.status()
        require(status["runningShell"] == dict(pid=pid, configPath=str(config), managedLaunch=True), status)
        if devmode:
            wait_for("confirmed DevMode startup", lambda: not self.status()["safemode"]["unconfirmedStarts"])
        print(f"  IpcReady=true pid={pid} ConfigPath={config}", flush=True)
        return pid

    def mounted(self):
        status = self.status()
        require(status["enabled"] and status["mounted"] and not status["disconnected"], status)
        info = json.loads(self.mount_json.read_text())
        require(int(userctl("show", "-p", "MainPID", "--value", info["unit"])) == info["pid"], info)
        output = run("findmnt", "-n", "-o", "FSTYPE", "--mountpoint", self.merged).stdout.strip()
        require(output == "fuse.fuse-overlayfs", f"Unexpected mount type: {output}")
        return info

    def baseline_identity(self):
        probe = self.lower / "DevModeIdentityProbe.qml"
        run("sudo", "-n", "tee", probe, input_text=IDENTITY_PROBE)
        try:
            env = dict(without_shell_overrides(), **self.env)
            env["ATMOSPHERA_DEVMODE"] = "0"
            result = run("qs", "-n", "-p", probe, "--no-color", env=env)
            for line in (result.stdout + result.stderr).splitlines():
                if "DEVMODE_IDENTITY " in line:
                    return json.loads(line.split("DEVMODE_IDENTITY ", 1)[1])
            raise RuntimeError(f"System identity probe produced no receipt:\n{result.stdout}{result.stderr}")
        finally:
            run("sudo", "-n", "rm", probe)

    def reload_probe(self):
        result = self.command("ipc", "devmodeIntegration", "state", check=False)
        if result.returncode == 0:
            return json.loads(result.stdout)
        return None

    def request_reload(self):
        result = self.dev("reload", check=False)
        if result.returncode and "Not ready to accept queries yet" in result.stderr:
            return False
        require(result.returncode == 0, f"dev reload failed: {result.stdout}{result.stderr}")
        return True

    def enable_from_system(self):
        # Use the detached operation route used by the Settings toggle.
        self.dev("--detached", "on")
        pid = self.wait_shell(True)
        self.mounted()
        return pid

    def scenario_enable(self):
        userctl("start", SHELL)
        self.wait_shell(False)
        identity = self.baseline_identity()
        require(identity["localDiskSource"].endswith(":local-disk") and identity["builtinSourceUrl"],
                identity)
        # A manual install can have the shell unit but lack the static mount unit.
        mount_unit = self.root / "units" / MOUNT
        self.remove_unit_link(mount_unit)
        userctl("daemon-reload")
        try:
            require(userctl("show", "-p", "LoadState", "--value", MOUNT) == "not-found",
                    "The static mount unit is still loaded")
            pid = self.enable_from_system()
            info = self.mounted()
        finally:
            userctl("link", "--runtime", mount_unit)
        require(info["unit"].startswith("atmosphera-devmode-mount-")
                and info["lowerDir"] == str(self.lower) and info["mergedDir"] == str(self.merged), info)
        print(f"  Isolated paths mounted by {info['unit']}", flush=True)
        shell = self.merged / "shell.qml"
        original = shell.read_text()
        (self.merged / "DevModeReloadProbe.qml").write_text(RELOAD_PROBE)
        shell.write_text(original.replace("ShellRoot {", "ShellRoot {\n  DevModeReloadProbe {}", 1))
        state = wait_for("merged identity and reload observer", self.reload_probe)
        require({key: state[key] for key in identity} == identity, (identity, state))
        require(ready_owner(shell) == pid, "DevMode identity probe unexpectedly replaced the shell process")
        (self.root / "identity.json").write_text(json.dumps({"system": identity, "merged": state}, indent=2))

    def scenario_copy_up(self):
        target = self.merged / self.modified
        target.write_text("devmode-direct\n")
        require((self.upper / self.modified).read_text() == "devmode-direct\n", "Direct write did not copy up")
        replacement = target.with_name(".devmode-atomic-save")
        replacement.write_text("devmode-atomic\n")
        replacement.replace(target)
        require((self.upper / self.modified).read_text() == "devmode-atomic\n", "Atomic write did not copy up")
        (self.merged / self.added).write_text("new file in the shell tree\n")
        (self.merged / self.deleted).unlink()
        status = self.status()
        kinds = {entry["path"]: entry["kind"] for entry in status["overrides"]}
        require(kinds.get(self.modified) == "modified" and kinds.get(self.added) == "added"
                and kinds.get(self.deleted) == "deleted", kinds)
        require(not any(".wh." in path for path in kinds), kinds)
        require(not list(self.upper.rglob("__pycache__")), "Python bytecode was copied into upper")
        expected = (f"--- a/{self.modified}\n+++ b/{self.modified}\n@@ -1 +1 @@\n"
                    f"-{self.original.rstrip()}\n+devmode-atomic\n")
        actual = self.dev("diff", self.modified).stdout
        require(actual == expected, (expected, actual))
        (self.root / "overrides.json").write_text(json.dumps(status["overrides"], indent=2))
        (self.root / "override.diff").write_text(actual)

    def scenario_live_reload(self):
        path = self.merged / "ShellSession.qml"
        original = path.read_bytes()
        pid = self.wait_shell(True)
        path.write_text(BROKEN_QML)

        def observed_failure():
            state = self.reload_probe()
            return state if state and state["failures"] >= 2 else None

        failure = wait_for("duplicate reload callbacks on a direct invalid edit", observed_failure)
        require(failure["toasts"] == 1 and "ShellSession.qml" in failure["error"], failure)
        require(ready_owner(self.merged / "shell.qml") == pid, "The working shell was lost on a reload error")
        path.write_bytes(original)
        wait_for("accepted atmosphera dev reload request", self.request_reload)

        def observed_repair():
            state = self.reload_probe()
            return state if state and not state["error"] and state["failures"] == 0 else None

        repair = wait_for("successful in-process reload after repair", observed_repair)
        require(ready_owner(self.merged / "shell.qml") == pid, "Repair did not preserve the running PID")
        (self.root / "reload.json").write_text(json.dumps({"failure": failure, "repair": repair}, indent=2))

    def verify_safe_mode(self, busy):
        self.wait_shell(False)
        status = self.status()
        safe = status["safemode"]
        require(safe["active"] and safe["reason"] == "startup-failed", safe)
        require("Failed to load configuration" in safe["errorText"] and "ShellSession.qml" in safe["errorText"], safe)
        require(status["enabled"] is False and status["mounted"] == busy and safe["mountBusy"] == busy, status)
        require((self.upper / "ShellSession.qml").read_text() == BROKEN_QML, "Safe Mode discarded the edit")
        (self.root / f"safemode-{busy}.json").write_text(json.dumps(status, indent=2))

    def recover(self):
        self.dev("reset", "ShellSession.qml")
        self.wait_shell(False)
        self.dev("retry")
        self.wait_shell(True)

    def scenario_safe_mode(self):
        userctl("stop", SHELL)
        (self.merged / "ShellSession.qml").write_text(BROKEN_QML)
        userctl("start", SHELL)
        self.verify_safe_mode(False)
        self.recover()

    def scenario_busy_mode(self):
        userctl("stop", SHELL)
        (self.merged / "ShellSession.qml").write_text(BROKEN_QML)
        with (self.merged / "shell.qml").open("rb"):
            userctl("start", SHELL)
            self.verify_safe_mode(True)
        self.recover()

    @contextmanager
    def lower_edit(self, relative, text):
        target = self.lower / relative
        original = target.read_text()
        try:
            run("sudo", "-n", "tee", target, input_text=text)
            yield
        finally:
            run("sudo", "-n", "tee", target, input_text=original)

    def scenario_off_on(self):
        self.dev("off")
        self.wait_shell(False)
        status = self.status()
        require(not status["mounted"] and not status["enabled"] and not status["safemode"]["mountBusy"], status)
        require((self.upper / self.added).is_file(), "Turning off discarded the added file")
        self.enable_from_system()
        require((self.merged / self.added).is_file() and not (self.merged / self.deleted).exists(),
                "Re-enabling did not restore the override view")
        info = self.mounted()
        require(info["unit"] == MOUNT, "A loaded static mount unit was not reused")
        before = info["generation"]
        with self.lower_edit("VERSION", "0.0.0-test-upstream\n"):
            require(self.status()["upstreamVersionChanged"], "Missing mounted-version drift")
            self.dev("on")
            self.wait_shell(True)
            status = self.status()
            require(self.mounted()["generation"] != before and status["mountVersion"] == "0.0.0-test-upstream"
                    and not status["upstreamVersionChanged"], status)
        self.dev("on")
        self.wait_shell(True)

    def install_again(self):
        # As a package manager does it: new files under the same names and version, one of them added.
        for name in ("VERSION", "shell.qml"):
            run("sudo", "-n", "cp", "-p", self.lower / name, self.lower / f"{name}.new")
            run("sudo", "-n", "mv", self.lower / f"{name}.new", self.lower / name)
        run("sudo", "-n", "tee", self.lower / self.installed_later, input_text="added by an update\n")

    def scenario_update(self):
        before = self.mounted()["generation"]
        userctl("restart", SHELL)
        self.wait_shell(True)
        require(self.mounted()["generation"] == before, "A plain restart replaced a fitting overlay")
        self.install_again()
        require(self.status()["upstreamVersionChanged"], "An install under the same version went unnoticed")
        refused = self.dev("reload", check=False)
        require(refused.returncode and "atmosphera dev on" in refused.stderr, refused)
        userctl("restart", SHELL)
        self.wait_shell(True)
        status, after = self.status(), self.mounted()["generation"]
        require(after != before and not status["upstreamVersionChanged"] and not status["safemode"]["active"], status)
        require((self.merged / self.installed_later).is_file() and (self.merged / self.added).is_file(),
                "The new overlay lacks the installed file or the user's file")
        self.install_again()
        with (self.merged / "shell.qml").open("rb"):
            userctl("restart", SHELL)
            self.wait_shell(False)
            status = self.status()
            require(status["safemode"]["active"] and status["safemode"]["mountBusy"] and status["mounted"]
                    and "turn on Developer Mode again" in status["safemode"]["errorText"], status)
        require((self.upper / self.added).is_file(), "An update removed the user's file")
        self.enable_from_system()
        require(self.mounted()["generation"] != after and not self.status()["safemode"]["active"], self.status())

    def scenario_reset(self):
        self.dev("reset", self.deleted)
        self.wait_shell(True)
        require((self.merged / self.deleted).read_bytes() == (self.lower / self.deleted).read_bytes(),
                "Reset did not restore the whiteouted file")
        directory = "Configs/hypr"
        inherited = f"{directory}/atmosphera.lua"
        unrelated = f"{directory}/atmosphera.conf"
        shutil.rmtree(self.merged / directory)
        (self.merged / directory).mkdir()
        (self.merged / inherited).write_text("overridden\n")
        kinds = {entry["path"]: entry["kind"] for entry in self.status()["overrides"]}
        require(kinds.get(directory) == "opaque-dir" and not (self.merged / unrelated).exists(), kinds)
        pid = ready_owner(self.merged / "shell.qml")
        refused = self.dev("reset", inherited, check=False)
        require(refused.returncode and f"atmosphera dev reset {directory}" in refused.stderr, refused)
        require((self.merged / inherited).read_text() == "overridden\n"
                and not (self.merged / unrelated).exists() and ready_owner(self.merged / "shell.qml") == pid,
                "Refused reset changed shell state or content")
        self.dev("reset", directory)
        self.wait_shell(True)
        require((self.merged / unrelated).read_bytes() == (self.lower / unrelated).read_bytes(),
                "Resetting the opaque directory did not restore unrelated lower entries")
        self.check_nested_opacity()
        self.dev("reset", "--all")
        self.wait_shell(True)
        require(not list(self.upper.iterdir()) and not self.status()["overrides"], "Reset all left upper entries")
        require((self.merged / self.modified).read_text() == self.original, "Reset did not restore lower bytes")

    def check_nested_opacity(self):
        target = f"{self.nested}/branch/deeper/inherited"
        hidden = (f"{self.nested}/branch/deeper/unrelated", f"{self.nested}/empty/hidden")
        # FUSE marks each recreated directory opaque. Seed the upper layer
        # while unmounted to test inherited entries beneath non-opaque dirs.
        self.dev("off")
        self.wait_shell(False)
        require(not self.merged.is_mount(), "Cannot seed the upper layer while mounted")
        (self.upper / target).parent.mkdir(parents=True)
        (self.upper / self.nested / "empty").mkdir()
        os.setxattr(self.upper / self.nested, "user.fuseoverlayfs.opaque", b"y")
        (self.upper / self.nested / ".wh..wh..opq").touch(mode=0o700)
        (self.upper / target).write_text("local edit\n")
        self.enable_from_system()
        kinds = {item["path"]: item["kind"] for item in self.status()["overrides"]
                 if item["path"].startswith(self.nested)}
        require(kinds == {self.nested: "opaque-dir", target: "modified"}, kinds)
        require(all(not (self.merged / path).exists() for path in hidden), hidden)
        pid = ready_owner(self.merged / "shell.qml")
        refused = self.dev("reset", target, check=False)
        require(refused.returncode and f"atmosphera dev reset {self.nested}" in refused.stderr, refused)
        require((self.merged / target).read_text() == "local edit\n"
                and all(not (self.merged / path).exists() for path in hidden)
                and ready_owner(self.merged / "shell.qml") == pid,
                "Refused nested reset changed the active FUSE view")
        self.dev("reset", self.nested)
        self.wait_shell(True)
        require(all((self.merged / path).read_bytes() == (self.lower / path).read_bytes()
                    for path in (target, *hidden)), "Resetting the whole folder did not restore the nested lower view")
        print("  Nested FUSE opacity: single-file reset refused; folder reset restored all lower paths", flush=True)

    def scenario_guards(self):
        self.dev("off")
        pid = self.wait_shell(False)
        unexpected = self.merged / "keep-me"
        unexpected.write_text("untouched\n")
        try:
            refused = self.dev("on", check=False)
            require(refused.returncode and "not empty" in refused.stderr, refused)
            require(unexpected.read_text() == "untouched\n", "Ownership guard mutated the unexpected file")
        finally:
            unexpected.unlink()
        run("sudo", "-n", "chmod", "0444", self.lower / "shell.qml")
        run("sudo", "-n", "chmod", "0555", self.lower)
        try:
            refused = self.dev("on", check=False)
            require(refused.returncode and "0444/0555" in refused.stderr and self.status()["nixUnsupported"], refused)
        finally:
            run("sudo", "-n", "chmod", "0755", self.lower)
            run("sudo", "-n", "chmod", "0644", self.lower / "shell.qml")
        require(ready_owner(self.lower / "shell.qml") == pid, "A guard replaced the running shell")
        pid = self.enable_from_system()
        duplicate = run(self.launcher, env={**without_shell_overrides(), **self.env})
        require("already running or starting in DevMode" in duplicate.stdout, duplicate)
        status = self.status()
        require(not status["safemode"]["active"] and status["enabled"]
                and ready_owner(self.merged / "shell.qml") == pid, status)

    def scenario_settings(self):
        # First remount with overrides to record their lower-file baselines.
        modified = "Configs/niri/atmosphera.kdl"
        original = (self.lower / modified).read_text()
        (self.merged / modified).write_text(original + "\n// Local example change\n")
        (self.merged / self.deleted).unlink()
        (self.merged / self.added).write_text("added\n")
        self.dev("on")
        pid = self.wait_shell(True)
        with self.lower_edit(modified, original + "\n// Upstream example change\n"):
            status = self.status()
            require(any(row["path"] == modified and row["upstreamChanged"]
                        for row in status["overrides"]), status)
            (self.root / "settings-status.json").write_text(json.dumps(status, indent=2))
            self.capture_settings(pid)

    def capture_settings(self, pid):
        session_env = dict(without_shell_overrides(), **self.env)
        outputs = json.loads(run("niri", "msg", "--json", "outputs", env=session_env).stdout)
        require(len(outputs) == 1, "The screenshot scenario requires one Niri output")
        name, output = next(iter(outputs.items()))
        previous = output["modes"][output["current_mode"]]
        previous_mode = f"{previous['width']}x{previous['height']}@{previous['refresh_rate'] / 1000:.3f}"
        try:
            run("niri", "msg", "output", name, "mode", "1920x1080@60.000", env=session_env)
            wait_for("1920x1080@60.000 output mode", lambda: niri_mode(session_env, name))
            expected = {"Developer Mode", "Open folder", "Reload shell", "Reset all"}
            self.command("ipc", "settings", "openTab", "general")
            wait_for("General tab", lambda: "Open folder" not in accessible_labels(pid))
            self.command("ipc", "settings", "openTab", "developer")
            wait_for("Developer controls with overridden files", lambda: expected <= accessible_labels(pid))
            require("Dismiss" not in accessible_labels(pid), "Unexpected error banner before the action")
            self.dev("--detached", "reset", "--", "../<b>invalid</b>")
            wait_for("dismissible action error in Developer Settings",
                     lambda: "Dismiss" in accessible_labels(pid))
            require("../<b>invalid</b>" in self.status()["safemode"]["lastActionError"],
                    "Detached reset did not persist its error details")
            image = self.root / "devmode-settings-tab.png"
            frame = settled_frame(session_env, name)
            header = frame[:24]
            require(header[:8] == b"\x89PNG\r\n\x1a\n"
                    and (int.from_bytes(header[16:20]), int.from_bytes(header[20:24])) == (1920, 1080),
                    "The full capture was not 1920x1080")
            image.write_bytes(frame)
            print(f"  Screenshot: {image}", flush=True)
            self.dev("dismiss-action-error")
            wait_for("dismissed action error in Developer Settings", lambda: (
                expected <= accessible_labels(pid) and "Dismiss" not in accessible_labels(pid)))
        finally:
            run("niri", "msg", "output", name, "mode", previous_mode, env=session_env)


def niri_mode(env, name):
    output = json.loads(run("niri", "msg", "--json", "outputs", env=env).stdout)[name]
    mode = output["modes"][output["current_mode"]]
    return (mode["width"], mode["height"], mode["refresh_rate"]) == (1920, 1080, 60000)


def settled_frame(env, name):
    previous = None

    def same_frame():
        nonlocal previous
        frame = subprocess.check_output(["grim", "-o", name, "-"], env=env, timeout=10)
        unchanged = frame == previous
        previous = frame
        return frame if unchanged else None

    return wait_for("two identical full frames after Settings transitions", same_frame)


def accessible_labels(pid):
    import gi

    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi, GLib

    labels = set()
    pending = [Atspi.get_desktop(0)]
    while pending:
        node = pending.pop()
        try:
            if node.get_role() != Atspi.Role.DESKTOP_FRAME and node.get_process_id() != pid:
                continue
            states = node.get_state_set()
            if states.contains(Atspi.StateType.SHOWING):
                labels.add(node.get_name())
            pending.extend(child for index in range(node.get_child_count())
                           if (child := node.get_child_at_index(index)) is not None)
        except GLib.Error:
            # A previous Settings generation can disappear during a tab change.
            continue
    return labels


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=SOURCE.parent / "i",
                        help="Fresh run directory next to the archived checkout")
    args = parser.parse_args()
    require(run("systemd-detect-virt", "--vm", check=False).returncode == 0,
            "Run this suite in a disposable VM")
    require(os.getuid() != 0, "Run the integration suite as the guest desktop user")
    tmp = Path(os.environ["TMPDIR"]).resolve(strict=True)
    require(not tmp.is_relative_to("/tmp"), "Use a disk-backed guest TMPDIR")
    root = args.workspace.resolve()
    require(root.parent == SOURCE.parent, "Use a fresh sibling workspace next to the exact archive")
    root.mkdir(mode=0o700)
    fixture = Integration(root)
    with fixture.services(), matching_manager_profile(fixture.env):
        for index, scenario in enumerate((
            fixture.scenario_enable, fixture.scenario_copy_up, fixture.scenario_live_reload,
            fixture.scenario_safe_mode, fixture.scenario_busy_mode, fixture.scenario_off_on,
            fixture.scenario_update, fixture.scenario_reset, fixture.scenario_guards, fixture.scenario_settings,
        ), 1):
            print(f"Scenario {index}: {scenario.__name__.removeprefix('scenario_')}", flush=True)
            scenario()
            print(f"Scenario {index}: PASS", flush=True)
    print("DEVMODE_INTEGRATION: 10/10 scenarios passed", flush=True)


if __name__ == "__main__":
    main()
