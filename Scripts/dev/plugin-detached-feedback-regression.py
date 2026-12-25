#!/usr/bin/env python3
"""Deferred launcher copy and native plugin-owned window feedback (guest only)."""

import argparse
from importlib.machinery import SourceFileLoader
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile
import time

from fixture_profile import without_shell_overrides
from plugin_core_probe import FIXTURES, copy_shell_tree, manifest, parse_guest_args, put_json, require


menu = SourceFileLoader("plugin_menu_regression", str(Path(__file__).with_name("plugin-menu-regression.py"))).load_module()


class MissingFeedback(AssertionError):
    """Only the expected baseline symptom is allowed to return red (1)."""


def instrument(path, needle, snippet):
    original = path.read_text()
    require(original.count(needle) == 1, f"fixture observation point missing: {path.name}: {needle}")
    path.write_text(original.replace(needle, needle + snippet))


def setup(source, work, displays):
    shell = copy_shell_tree(source, work)
    instrument(shell / "shell.qml", "ShellRoot {", "\n  PluginDetachedFeedbackObserver {}")
    (shell / "PluginDetachedFeedbackObserver.qml").write_bytes(
        (FIXTURES / "plugin-detached-feedback-observer.qml").read_bytes())
    instrument(shell / "Modules/Toast/ToastScreen.qml", "        id: toastItem", """
        onTitleChanged: if (title.startsWith("M4b "))
          console.log("M4B_RENDER", JSON.stringify([title, panel.screen?.name ?? "", panel.screen === root.screen]));""")
    instrument(shell / "Modules/Tooltip/Tooltip.qml", '  color: "transparent"', """
  property bool fixtureM4bPopup: false
  onBackingWindowVisibleChanged: {
    if (backingWindowVisible && text.startsWith("M4b ")) {
      fixtureM4bPopup = true;
      const item = anchor.item;
      console.log("M4B_POPUP", JSON.stringify([text, item?.objectName, item?.QsWindow.window?.objectName,
                                               screen?.name, hostScreen === screen, direction,
                                               anchor.rect.x, anchor.rect.y, width, height, item?.height]));
    } else if (fixtureM4bPopup && !backingWindowVisible) {
      fixtureM4bPopup = false;
      console.log("M4B_POPUP_RETIRED");
    }
  }
  onTextChanged: if (fixtureM4bPopup)
    console.log("M4B_POPUP_UPDATED", JSON.stringify(text));""")
    instrument(shell / "Modules/Tooltip/Tooltip.qml", "  Component.onDestruction: {", """
    if (fixtureM4bPopup)
      console.log("M4B_POPUP_RETIRED");""")
    config, cache, runtime = (work / name for name in ("config", "cache", "r"))
    cache.mkdir()
    runtime.mkdir(mode=0o700)
    plugin = config / "plugins/m4b-fixture/1.0.0"
    manifest(plugin, "m4b-fixture", "1.0.0")
    info = json.loads((plugin / "manifest.json").read_text())
    info["entryPoints"]["launcherProvider"] = "Provider.qml"
    put_json(plugin / "manifest.json", info)
    for entry in ("Main", "Provider"):
        (plugin / f"{entry}.qml").write_bytes((FIXTURES / f"plugin-detached-feedback-{entry.lower()}.qml").read_bytes())
    put_json(plugin.parent / ".versions.json", {"active": "1.0.0", "previous": None})
    put_json(config / "plugins.json", {"version": 6, "sources": [], "states": {"m4b-fixture": {"enabled": True}}})
    settings = config / "settings"
    settings.mkdir()
    put_json(settings / "appLauncher.json", {"overviewLayer": False, "viewMode": "list"})
    put_json(settings / "bar.json", {"widgets": {"left": [], "center": [], "right": []}})
    enabled = [name for name, info in displays.items() if info["logical"]]
    if len(enabled) > 1:
        put_json(settings / "notifications.json", {"monitors": [enabled[0]]})
    put_json(cache / "shell-state.json", {"changelogState": {"lastSeenVersion": "v" + (source / "VERSION").read_text().strip()}})
    return shell, dict(XDG_RUNTIME_DIR=str(runtime), WAYLAND_DISPLAY="/run/user/1000/wayland-1",
                       PIPEWIRE_RUNTIME_DIR="/run/user/1000", XDG_CONFIG_HOME=str(work / "xdg"),
                       XDG_DATA_HOME=str(work / "data"), ATMOSPHERA_CONFIG_DIR=str(config) + "/",
                       ATMOSPHERA_CACHE_DIR=str(cache) + "/", ATMOSPHERA_STATE_DIR=str(work / "state") + "/",
                       ATMOSPHERA_UPGRADELOG_URL="http://127.0.0.1:9", QT_FORCE_STDERR_LOGGING="1", LC_ALL="C.UTF-8")


class Probe:
    def __init__(self, cmd, env, log, process):
        self.cmd, self.env, self.log, self.process = cmd, env, log, process

    def ipc(self, method, *args):
        return menu.run([*self.cmd, "ipc", "call", "m4bFixture", method, *args],
                        env=self.env, capture_output=True, text=True).stdout.strip()

    def expect(self, method, *args, ok=True):
        value = self.ipc(method, *args)
        require(value == str(ok).lower(), f"{method} {args}: expected {ok}; got {value}")

    def state(self):
        return json.loads(self.ipc("readback"))

    def log_text(self):
        return self.log.read_text(errors="replace")

    def rows(self, marker):
        tag = f" {marker} "
        return [json.loads(line.split(tag, 1)[1]) for line in self.log_text().splitlines() if tag in line]

    def wait(self, observe, predicate, reason, timeout=12):
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            require(self.process.poll() is None, "shell exited during fixture")
            try:
                last = observe()
            except (sp.CalledProcessError, json.JSONDecodeError) as exc:
                last = str(exc)
            else:
                if predicate(last):
                    return last
            time.sleep(0.10)
        raise AssertionError(f"{reason}: {last}")

    def toast(self, title, output):
        expected = [[title, output, True]]
        for marker in ("M4B_ADMIT", "M4B_RENDER"):
            rows = self.wait(lambda: self.rows(marker), lambda rows: any(r[0] == title for r in rows), f"{title} missing {marker}")
            require([row for row in rows if row[0] == title] == expected, f"{marker} wrong output or count: {rows}")


def launcher(probe, send, displays, session):
    screens = [item["logical"] for item in displays.values() if item["logical"]]
    width = max(rect["x"] + rect["width"] for rect in screens)
    height = max(rect["y"] + rect["height"] for rect in screens)
    require(min(rect["x"] for rect in screens) == min(rect["y"] for rect in screens) == 0, "expected zero-origin layout")

    def admit(path):
        probe.expect("launch", "open")
        probe.wait(probe.state, lambda s: s["launcherOpen"], "launcher did not open")
        probe.expect("launch", "search")
        state = probe.wait(probe.state, lambda s: s["result"] == "M4b deferred result" and s["rect"], "fixture result not mounted")
        if path == "activate":
            probe.expect("launch", "activate")
        else:
            x, y, w, h = state["rect"]
            send(f"move {int(x + w / 2)} {int(y + h / 2)} {width} {height}")
            probe.wait(probe.state, lambda s: s["hovered"], "row action hover not delivered")
            send("button 272 1")
            send("button 272 0")
        closed = probe.wait(probe.state, lambda s: s["path"] == path and not s["launcherOpen"] and s["coreDestroyed"],
                            "action did not run and destroy the launcher")
        probe.expect("saveAdmission")
        probe.expect("ordinary", ok=False)
        probe.expect("acquireClosed", ok=False)
        require(not closed["receipt"] or (closed["same"] and closed["frozen"]), "receipt was replaced or mutable")
        return closed

    def pasted():
        return sp.run(["wl-paste", "--no-newline"], env=session, capture_output=True, timeout=3).stdout

    missing = []
    for path in ("activate", "row"):
        closed = admit(path)
        token = f"m4b-copy-{path}"
        probe.ipc("clipboard", token)
        probe.wait(pasted, lambda data: data == token.encode(), "clipboard consumer did not read the fixture token")
        title = f"M4b {path} copied"
        if not closed["receipt"]:
            probe.expect("finish", title, ok=False)
            missing.append(path)
            continue
        probe.expect("finish", title)
        probe.toast(title, closed["output"])
        probe.expect("finish", title, ok=False)
        probe.expect("finish", title, ok=False)
    if missing:
        raise MissingFeedback(f"action -> close/destruction -> clipboard readback, but no deferred receipt: {missing}")

    for cause in ("expiry", "replacement"):
        require(admit("activate")["receipt"], f"{cause} test did not acquire a receipt")
        if cause == "expiry":
            probe.wait(probe.state, lambda s: s["expired"], "receipt deadline did not arrive", timeout=40)
        else:
            probe.expect("replaceProvider")
        title = f"M4b stale {cause}"
        probe.expect("finish", title, ok=False)
        probe.expect("finish", title, ok=False)
    for marker in ("M4B_ADMIT", "M4B_RENDER"):
        require([r[0] for r in probe.rows(marker)] == ["M4b renderer control", "M4b activate copied", "M4b row copied"],
                f"{marker}: duplicate or stale toast")
    require(probe.log_text().count("Ignoring feedback from a stale deferred toast receipt") == 4, "stale receipt warnings did not coalesce")


def mapped_popups(trace, kind):
    """Return compositor geometry for popups actually configured for the fixture parent."""
    if kind == "panel":
        layer = re.search(r'get_layer_surface\(new id zwlr_layer_surface_v1[#@](\d+), [^\n]*"m4b-panel"', trace)
        if not layer:
            return []
        attached = rf"zwlr_layer_surface_v1[#@]{layer[1]}\.get_popup\(xdg_popup[#@](\d+)\)"
    else:
        tops = re.finditer(r'xdg_surface[#@](\d+)\.get_toplevel\(new id xdg_toplevel[#@](\d+)\)', trace)
        surface = next((t[1] for t in tops if re.search(rf'xdg_toplevel[#@]{t[2]}\.set_title\("M4b floating fixture"\)', trace[t.end():])), None)
        if not surface:
            return []
        attached = rf"get_popup\(new id xdg_popup[#@](\d+), xdg_surface[#@]{surface},"
    result = []
    for popup in re.finditer(attached, trace):
        position = re.search(rf"xdg_popup[#@]{popup[1]}\.configure\((-?\d+), (-?\d+), (\d+), (\d+)\)", trace[popup.end():])
        if position:
            result.append(tuple(map(int, position.groups())))
    return result


def detached(probe):
    def op(kind, step, ok=True):
        probe.expect("detached", kind, step, ok=ok)

    missing = []
    for kind in ("panel", "floating"):
        op(kind, "open")
        ready = probe.wait(probe.state, lambda s: s[kind], f"real {kind} did not become visible")
        toast, tip = (probe.ipc("detached", kind, step) for step in ("toast", "tip"))
        require(toast in ("true", "false") and tip in ("true", "false"), "invalid fixture reply")
        if toast == "false" or tip == "false":
            missing.append((kind, toast, tip))
            continue
        probe.toast(f"M4b {kind} toast", ready["output"])
        row = probe.wait(lambda: next((r for r in probe.rows("M4B_POPUP") if r[0] == f"M4b {kind} tip"), None),
                         bool, f"{kind} tooltip never showed")
        require(row[1:6] == [f"m4b-{kind}-anchor", f"m4b-{kind}", ready["output"], True, "bottom"]
                and row[7] >= row[10] and row[8] > 0 and row[9] > 0, f"wrong anchor or geometry: {row}")
        positions = probe.wait(lambda: mapped_popups(probe.log_text(), kind), bool, f"Wayland did not attach {kind} popup")
        require(all(w > 0 and h > 0 and y > 150 for _, y, w, h in positions), f"not below centered native anchor: {positions}")
        op(kind, "update")
        probe.wait(lambda: probe.rows("M4B_POPUP_UPDATED"), lambda rows: f"M4b {kind} updated" in rows, "tooltip did not update")
    if missing:
        require([r[0] for r in probe.rows("M4B_ADMIT")] == ["M4b renderer control"] and not probe.rows("M4B_POPUP"),
                f"unexpected partial detached feedback: {missing}")
        raise MissingFeedback(f"native windows visible with no detached toast/tooltip: {missing}")

    for step in ("foreign-show", "foreign-update", "foreign-hide", "refused"):
        op("panel", step, False)
    op("panel", "hide")
    probe.wait(probe.log_text, lambda text: text.count(" M4B_POPUP_RETIRED") == 1, "leave did not retire only the panel tooltip")
    op("floating", "update")
    op("panel", "pending")
    op("panel", "hide")
    op("panel", "update", False)
    op("panel", "pending")
    op("panel", "close")
    op("panel", "update", False)
    op("panel", "toast", False)
    require([r[0] for r in probe.rows("M4B_POPUP")] == ["M4b panel tip", "M4b floating tip"], "pending or refused tooltip rendered")
    probe.ipc("disable")
    probe.wait(probe.state, lambda s: not s["main"] and not s["floating"], "plugin did not unload")
    probe.wait(probe.log_text, lambda text: text.count(" M4B_POPUP_RETIRED") == 2, "unload did not retire visible tooltip")


def run_case(source, output, work, case, session):
    displays = json.loads(menu.run(["niri", "msg", "--json", "outputs"], env=session, capture_output=True).stdout)
    put_json(output / "outputs.json", displays)
    shell, isolated = setup(source, work, displays)
    env = dict(session, **isolated)
    cmd = ["qs", "--no-color", "-p", shell]
    log_path = output / "shell.log"
    missing = None
    with log_path.open("w") as log, menu.pointer(source, work, session) as send:
        with sp.Popen(["timeout", "-k", "4s", "145s", *cmd, "-n"], env=dict(env, WAYLAND_DEBUG="client"),
                      stdout=log, stderr=sp.STDOUT) as process:
            probe = Probe(cmd, env, log_path, process)
            try:
                ready = probe.wait(probe.state, lambda s: s["settings"] and s["main"] and s["provider"] and s["output"], "fixture did not load")
                probe.expect("rendererControl")
                probe.toast("M4b renderer control", ready["output"])
                if case == "launcher":
                    launcher(probe, send, displays, session)
                else:
                    detached(probe)
            except MissingFeedback as exc:
                missing = str(exc)
            finally:
                try:
                    if process.poll() is None:
                        probe.ipc("quit")
                    require(process.wait(timeout=8) == 0, "fixture did not exit cleanly")
                finally:
                    if case == "launcher":
                        menu.run(["wl-copy", "--clear"], env=session)
    print(f"M4B_JOINED {case}", flush=True)
    if missing:
        print(f"M4B_RED {case}: {missing}", flush=True)
        return 1
    print(f"M4B_PASS {case}", flush=True)
    return 0


def main():
    selector = argparse.ArgumentParser(add_help=False)
    selector.add_argument("--case", choices=("launcher", "detached"), required=True)
    args, sys.argv[1:] = selector.parse_known_args()
    source, output, session = parse_guest_args(__doc__)
    session = dict(without_shell_overrides(), **session)
    session.update(XDG_RUNTIME_DIR="/run/user/1000", DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/1000/bus", WAYLAND_DISPLAY="wayland-1")
    try:
        with tempfile.TemporaryDirectory(prefix="m4b-", dir=os.environ["TMPDIR"]) as scratch:
            return run_case(source, output, Path(scratch), args.case, session)
    except (AssertionError, OSError, sp.SubprocessError) as exc:
        print(f"M4B_ERROR {args.case}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
