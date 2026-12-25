#!/usr/bin/env python3
"""Exercise plugin requests against a private shell on a two-output guest session."""

import argparse
from importlib.machinery import SourceFileLoader
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

from fixture_profile import without_shell_overrides
from plugin_core_probe import FIXTURES, copy_shell_tree, manifest, parse_guest_args, put_json, require


feedback = SourceFileLoader("plugin_detached_feedback_regression", str(
    Path(__file__).with_name("plugin-detached-feedback-regression.py"))).load_module()


class MissingRequests(AssertionError):
    """The unmodified baseline deliberately lacks the additive API."""


class Probe(feedback.Probe):
    def ipc(self, method, *args):
        return sp.run([*self.cmd, "ipc", "call", "m5Fixture", method, *args], env=self.env,
                      check=True, capture_output=True, text=True, timeout=6).stdout.strip()

    def screen(self, name, **expected):
        def observe():
            return next(row for row in self.state()["screens"] if row["name"] == name)

        return self.wait(observe, lambda row: all(row[key] == value for key, value in expected.items()),
                         f"{name}: expected {expected}")

    def events(self, expected):
        self.wait(lambda: self.state()["events"], lambda events: events == expected,
                  f"wrong completion sequence, expected {expected}")


def setup(source, work, overlay, capture_only=False):
    shell = copy_shell_tree(source, work)
    feedback.instrument(shell / "shell.qml", "ShellRoot {", "\n  PluginShellRequestsObserver {}")
    (shell / "PluginShellRequestsObserver.qml").write_bytes(
        (FIXTURES / "plugin-shell-requests-observer.qml").read_bytes())
    feedback.instrument(shell / "Modules/Panels/Launcher/LauncherCore.qml", '  property string searchText: ""',
                         "\n  readonly property bool m5Focus: root.Window.active && searchInput.inputItem.activeFocus")
    if capture_only:
        # Use real SettingsPanel/SmartPanel lifecycle and close admission with
        # inert content: native Settings navigation stalls on the VM baseline.
        feedback.instrument(shell / "Modules/MainScreen/MainScreen.qml", "    SettingsPanel {\n      id: settingsPanel",
                             "\n      panelContent: Item {}")
    config, cache, runtime = (work / name for name in ("config", "cache", "r"))
    cache.mkdir()
    runtime.mkdir(mode=0o700)
    plugin = config / "plugins/m5-fixture/1.0.0"
    manifest(plugin, "m5-fixture", "1.0.0")
    info = json.loads((plugin / "manifest.json").read_text())
    info["entryPoints"]["barWidget"] = "Bar.qml"
    put_json(plugin / "manifest.json", info)
    (plugin / "Bar.qml").write_bytes((FIXTURES / "plugin-shell-requests-bar.qml").read_bytes())
    (plugin / "Main.qml").write_text("import QtQuick\nItem {\n  required property var pluginApi\n  property var bars: ({})\n}\n")
    put_json(plugin.parent / ".versions.json", {"active": "1.0.0", "previous": None})
    put_json(config / "plugins.json", {"version": 6, "sources": [], "states": {"m5-fixture": {"enabled": True}}})
    settings = config / "settings"
    settings.mkdir()
    put_json(settings / "appLauncher.json", {"overviewLayer": overlay, "viewMode": "list"})
    put_json(settings / "bar.json", {"widgets": {"left": [{"id": "plugin:m5-fixture"}], "center": [], "right": []}})
    put_json(settings / "ui.json", {"settingsPanelMode": "centered"})
    put_json(cache / "shell-state.json", {"changelogState": {"lastSeenVersion": "v" + (source / "VERSION").read_text().strip()}})
    return shell, dict(XDG_RUNTIME_DIR=str(runtime), WAYLAND_DISPLAY="/run/user/1000/wayland-1",
                       PIPEWIRE_RUNTIME_DIR="/run/user/1000", XDG_CONFIG_HOME=str(work / "xdg"),
                       XDG_DATA_HOME=str(work / "data"), ATMOSPHERA_CONFIG_DIR=str(config) + "/",
                       ATMOSPHERA_CACHE_DIR=str(cache) + "/", ATMOSPHERA_STATE_DIR=str(work / "state") + "/",
                       ATMOSPHERA_UPGRADELOG_URL="http://127.0.0.1:9", QT_FORCE_STDERR_LOGGING="1", LC_ALL="C.UTF-8")


def panels(probe, first, second):
    probe.expect("panelIntent", second, "bar", "battery", "toggle", "foreign", ok=False)
    probe.expect("panelIntent", second, "mock", "battery", "toggle", "-")
    probe.expect("panelIntent", second, "mock", "sessionMenu", "open", "-", ok=False)
    probe.expect("panelIntent", second, "native", "sessionMenuPanel", "open", "-", ok=False)
    for name in (first, second):
        probe.screen(name, battery=False, session=False)
    probe.expect("panelIntent", second, "bar", "battery", "toggle", "bar")
    probe.screen(second, battery=True, anchor=True)
    probe.expect("panelOpen", second, "battery")
    probe.expect("panelOpen", first, "battery", ok=False)
    probe.expect("panelIntent", second, "bar", "battery", "toggle", "-")
    probe.screen(second, battery=False)
    probe.ipc("barless", first, "false")
    probe.screen(second, bar=False)
    probe.expect("panelIntent", second, "native", "sessionMenu", "open", "-", ok=False)
    probe.screen(first, session=False)
    probe.ipc("barless", first, "true")
    probe.screen(second, ready=True, bar=False)
    probe.expect("panelIntent", second, "native", "sessionMenu", "open", "-")
    probe.screen(second, session=True, defaultPosition=True)
    probe.expect("panelIntent", second, "native", "sessionMenu", "toggle", "-")
    probe.screen(second, session=False)


def launcher(probe, first, second, events):
    probe.expect("launcher", second, "toggle", ">cmd m5-seed", ">cmd", "lease")
    probe.screen(second, launcher=True, query=">cmd m5-seed", focused=True)
    probe.expect("launcher", first, "close", "-", "-", "", ok=False)
    probe.screen(second, launcher=True, query=">cmd m5-seed", focused=True)
    sp.run(["wtype", "-k", "End", "-k", "x"], env=probe.env, check=True, timeout=6)
    probe.screen(second, launcher=True, query=">cmd m5-seedx", focused=True)
    probe.expect("launcher", second, "toggle", ">clip m5-next", ">clip", "")
    probe.screen(second, launcher=True, query=">clip m5-next", focused=True)
    probe.events(events)
    probe.expect("launcher", second, "toggle", ">clip ignored", ">clip", "")
    probe.screen(second, launcher=False)
    events.append(["closed", "lease", second])
    probe.events(events)
    probe.expect("rapid", first, second)
    probe.screen(second, launcher=True, query=">cmd m5-new", focused=True)
    probe.screen(first, launcher=False)
    events.append(["closed", "old", first])
    probe.events(events)
    probe.expect("launcher", second, "close", "-", "-", "")
    probe.screen(second, launcher=False)
    events.append(["closed", "new", second])
    probe.events(events)


def native_launcher_focus(probe, display):
    # Niri directs keys to the focused output. Use the same output for the
    # native control and the plugin request, without directly focusing either field.
    sp.run(["niri", "msg", "action", "focus-monitor", display], env=probe.env, check=True, timeout=6)
    probe.ipc("nativeLauncher", display)
    probe.screen(display, launcher=True, focused=True)
    sp.run(["wtype", "-k", "x"], env=probe.env, check=True, timeout=6)
    probe.screen(display, launcher=True, query="x", focused=True)
    probe.ipc("nativeLauncher", display)
    probe.screen(display, launcher=False)


def capture(probe, first, second, events):
    probe.expect("showCapturePanel", first)
    before = probe.screen(first, settings=True, launcher=False)
    probe.ipc("veto", "true")
    probe.expect("launcher", first, "open", ">cmd m5-refused", "-", "dirty", ok=False)
    probe.screen(first, settings=True, settingsClosing=False, launcher=False,
                 query=before["query"], focused=before["focused"])
    probe.expect("capture", first, ok=False)
    probe.screen(first, settings=True, settingsClosing=False)
    probe.expect("capture", second)
    events.append(["capture", second, True, False, False])
    probe.events(events)
    probe.screen(first, settings=True, settingsClosing=False)
    probe.ipc("veto", "false")
    probe.expect("capture", first)
    events.append(["capture", first, True, False, False])
    probe.events(events)
    probe.screen(first, settings=False, settingsClosing=False)


def run_case(source, output, work, mode, session):
    shell, isolated = setup(source, work, mode == "overlay", mode == "capture")
    env = dict(session, **isolated)
    cmd = ["qs", "--no-color", "-p", shell]
    log_path = output / "shell.log"
    missing = None
    with log_path.open("w") as log, sp.Popen(["timeout", "-k", "4s", "180s", *cmd, "-n"],
                                            env=env, stdout=log, stderr=sp.STDOUT) as process:
        probe = Probe(cmd, env, log_path, process)
        try:
            state = probe.wait(probe.state, lambda s: s["loaded"] and len(s["screens"]) >= 2
                               and all(row["ready"] and row["bar"] for row in s["screens"]),
                               "private shell and two output origins did not become ready")
            first, second = [row["name"] for row in state["screens"][:2]]
            if state["methods"] == ["undefined"] * 4:
                raise MissingRequests("live plugin and panel hosts ready, but the placement API has no shell requests")
            require(state["methods"] == ["function"] * 4, f"incomplete API: {state['methods']}")
            events = []
            if mode == "capture":
                capture(probe, first, second, events)
            else:
                if mode == "panel":
                    panels(probe, first, second)
                    events.extend([["mock", "battery", "toggle"], ["mock", "sessionMenu", "open"]])
                    probe.events(events)
                native_launcher_focus(probe, second)
                launcher(probe, first, second, events)
        except MissingRequests as exc:
            missing = str(exc)
        except (AssertionError, OSError, sp.SubprocessError) as exc:
            print(f"M5_ASSERT {mode}: {exc}", file=sys.stderr, flush=True)
            raise
        finally:
            if process.poll() is None:
                probe.ipc("quit")
            require(process.wait(timeout=8) == 0, "fixture did not exit cleanly")
    print(f"M5_JOINED {mode}", flush=True)
    if missing:
        print(f"M5_RED {mode}: {missing}", flush=True)
        return 1
    print(f"M5_PASS {mode}", flush=True)
    return 0


def main():
    selector = argparse.ArgumentParser(add_help=False)
    selector.add_argument("--mode", choices=("panel", "overlay", "capture"), required=True)
    args, sys.argv[1:] = selector.parse_known_args()
    source, output, session = parse_guest_args(__doc__)
    session = dict(without_shell_overrides(), **session)
    session.update(DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/1000/bus")
    try:
        with tempfile.TemporaryDirectory(prefix="m5-", dir=os.environ["TMPDIR"]) as scratch:
            return run_case(source, output, Path(scratch), args.mode, session)
    except (AssertionError, OSError, sp.SubprocessError) as exc:
        print(f"M5_ERROR {args.mode}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
