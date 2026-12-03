#!/usr/bin/env python3
"""Real shell and mock host, sharing an API without sharing feedback."""

from importlib.machinery import SourceFileLoader
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile
import time

from plugin_core_probe import FIXTURES, copy_shell_tree, manifest, parse_guest_args, put_json, require


menu = SourceFileLoader("plugin_menu_regression", str(Path(__file__).with_name("plugin-menu-regression.py"))).load_module()


def native_toast_retired(log):
    """Observe a configured layer's first buffer commit and its later destruction."""
    trace = log.read_text(errors="replace")
    created = re.search(r'get_layer_surface\(new id zwlr_layer_surface_v1[#@](\d+), '
                        r'wl_surface[#@](\d+), [^\n]*"atmosphera-toast-', trace)
    if not created:
        return False
    layer, surface = created.groups()
    layer = rf"zwlr_layer_surface_v1[#@]{layer}"
    surface = rf"wl_surface[#@]{surface}"
    lifecycle = rf"{layer}\.configure\([^\n]*\).*?{surface}\.attach\(wl_buffer[#@]\d+[^\n]*\).*?{surface}\.commit\(\).*?{layer}\.destroy\(\)"
    return re.search(lifecycle, trace[created.end():], re.DOTALL) is not None


def check(source, output, work, session_env):
    case = os.environ.get("ATMOSPHERA_FEEDBACK_CASE", "all")
    displays = json.loads(menu.run(["niri", "msg", "--json", "outputs"], env=session_env, capture_output=True).stdout)
    screens = [item["logical"] for item in displays.values() if item["logical"]]
    width = max(s["x"] + s["width"] for s in screens)
    height = max(s["y"] + s["height"] for s in screens)
    require(min(s["x"] for s in screens) == min(s["y"] for s in screens) == 0, "expected zero-origin guest layout")
    shell = copy_shell_tree(source, work)
    entry = shell / "shell.qml"
    if case == "core":
        entry.write_text("import Quickshell\nShellRoot { PluginFeedbackAbout {} }\n")
        version_tab = shell / "Modules/Panels/Settings/Tabs/About/VersionSubTab.qml"
        original = version_tab.read_text()
        hook = "id: copyBtn"
        require(original.count(hook) == 1, "cannot locate the real About copy control")
        version_tab.write_text(original.replace(hook, hook + '\n      objectName: "feedbackFixtureCopy"'))
        fixture = (FIXTURES / "plugin-feedback-about.qml").read_text()
        # Older sources don't declare the capability at all; don't assign an unknown property.
        if re.search(r"^[ \t]*(?:required[ \t]+)?property[ \t]+var[ \t]+feedback\b", original, re.MULTILINE):
            fixture = fixture.replace("// FEEDBACK_FIXTURE_HOST", "feedback: mockHost")
        (shell / "PluginFeedbackAbout.qml").write_text(fixture)
    else:
        entry.write_text(entry.read_text().replace("ShellRoot {", "ShellRoot {\n  PluginFeedbackObserver {}", 1))
        (shell / "PluginFeedbackObserver.qml").write_bytes((FIXTURES / "plugin-feedback-observer.qml").read_bytes())
        combo_fixture = (FIXTURES / "plugin-feedback-combo-lease.qml").read_text()
        (shell / "PluginFeedbackComboLease.qml").write_text(combo_fixture.replace('../../../Services/', 'Services/', 1))
    if case in ("command", "launcher", "all"):
        # Record the displayed title and when each output clears its active toast.
        # Only the calculator queue leg overrides the stock replacement policy.
        toast = shell / "Modules/Toast/ToastScreen.qml"
        original = toast.read_text()
        active = "  property var activeToast: null"
        renderer = "      Toast {\n        id: toastItem"
        replacement = "property bool replaceOnNew: true"
        require(all(original.count(needle) == 1 for needle in (active, renderer, replacement)),
                "cannot instrument toast lifetime")
        toast.write_text(original.replace(replacement, 'property bool replaceOnNew: activeToast?.title !== "Prior feedback"').replace(
            active, active + '''
  property string lastActiveTitle: ""
  onActiveToastChanged: {
    if (!activeToast && lastActiveTitle)
      console.log("FEEDBACK_RETIRE", screen.name, lastActiveTitle);
    lastActiveTitle = activeToast?.title ?? "";
  }''').replace(
            renderer, renderer + '\n        onTitleChanged: if (title) console.log("FEEDBACK_RENDER", panel.screen.name, title)'))
    config, cache, runtime = (work / name for name in ("config", "cache", "r"))
    cache.mkdir()
    runtime.mkdir(mode=0o700)
    plugin = config / "plugins/feedback-fixture/1.0.0"
    manifest(plugin, "feedback-fixture", "1.0.0")
    info = json.loads((plugin / "manifest.json").read_text())
    info["entryPoints"]["barWidget"] = "View.qml"
    info["entryPoints"]["launcherProvider"] = "Provider.qml"
    put_json(plugin / "manifest.json", info)
    (plugin / "View.qml").write_bytes((FIXTURES / "plugin-feedback-view.qml").read_bytes())
    (plugin / "Provider.qml").write_bytes((FIXTURES / "plugin-feedback-provider.qml").read_bytes())
    put_json(plugin.parent / ".versions.json", {"active": "1.0.0", "previous": None})
    put_json(config / "plugins.json", {"version": 6, "sources": [], "states": {"feedback-fixture": {"enabled": True}}})
    settings = config / "settings"
    settings.mkdir()
    put_json(settings / "bar.json", {"position": "top", "widgets": {"left": [], "center": [{"id": "plugin:feedback-fixture"}],
                                                                          "right": [{"id": "KeepAwake"}]}})
    put_json(settings / "controlCenter.json", {"cards": [{"id": "shortcuts-card", "enabled": True}],
                                               "shortcuts": {"left": [{"id": "KeepAwake"}], "right": []}})
    put_json(settings / "ui.json", {"settingsPanelMode": "centered"})
    put_json(settings / "appLauncher.json", {"overviewLayer": False})
    put_json(cache / "shell-state.json", {"changelogState": {"lastSeenVersion": "v" + (source / "VERSION").read_text().strip()}})
    env = dict(session_env, XDG_RUNTIME_DIR=str(runtime), WAYLAND_DISPLAY="/run/user/1000/wayland-1",
               PIPEWIRE_RUNTIME_DIR="/run/user/1000", XDG_CONFIG_HOME=str(work / "xdg"),
               XDG_DATA_HOME=str(work / "data"), ATMOSPHERA_CONFIG_DIR=str(config) + "/",
               ATMOSPHERA_CACHE_DIR=str(cache) + "/", ATMOSPHERA_STATE_DIR=str(work / "state") + "/",
               ATMOSPHERA_UPGRADELOG_URL="http://127.0.0.1:9", QT_FORCE_STDERR_LOGGING="1", LC_ALL="C.UTF-8")
    cmd = ["qs", "--no-color", "-p", shell]
    with (output / "shell.log").open("w") as log, menu.pointer(source, work, session_env) as send:
        process_env = dict(env, WAYLAND_DEBUG="client") if case in ("native", "all") else env
        with sp.Popen(["timeout", "-k", "4s", "130s", *cmd, "-n"], stdout=log, stderr=sp.STDOUT,
                      env=process_env) as process:
            def call(method, *args):
                return menu.run([*cmd, "ipc", "call", "feedbackFixture", method, *args], env=env,
                                capture_output=True, text=True).stdout.strip()

            def wait_for(observe, predicate, reason):
                last = None
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    require(process.poll() is None, "shell exited before feedback case")
                    try:
                        last = observe()
                    except sp.CalledProcessError as exc:
                        last = f"IPC {exc.returncode}: {exc.stderr}"
                        time.sleep(0.15)
                        continue
                    except json.JSONDecodeError:
                        last = "invalid JSON receipt"
                        time.sleep(0.15)
                        continue
                    except sp.TimeoutExpired as exc:
                        raise AssertionError(f"{reason}: observation timed out ({exc.cmd})") from exc
                    if predicate(last):
                        return last
                    time.sleep(0.10)
                raise AssertionError(f"{reason}: {last}")

            def wait(predicate, reason):
                return wait_for(lambda: json.loads(call("readback")), predicate, reason)

            def point_at(rect):
                x, y, w, h = rect
                px, py = int(x + w / 2), int(y + h / 2)
                require(0 <= px < width and 0 <= py < height, f"control lies outside output: {rect}")
                send(f"move {px} {py} {width} {height}")

            def click():
                send("button 272 1")
                send("button 272 0")

            def operation(target, step, expected="true"):
                reply = call(target, step)
                require(reply == expected, f"{target} {step} failed: {reply}")

            def runtime_log():
                return (output / "shell.log").read_text()

            def test_command():
                warning = "Ignoring feedback from a retired result host"
                for query in (">au-ref", ">", ">feedback refresh", "refresh fixture"):
                    operation("launch", "open")
                    state = wait(lambda s: s["launcherMode"], "launcher did not open")
                    wait_for(lambda: call("selectRefresh", query), lambda reply: reply == "true",
                             f"refresh row did not appear for {query!r}")
                    start = len(runtime_log())
                    operation("launch", "activate")
                    activation = wait_for(lambda: runtime_log()[start:], lambda log: "FEEDBACK_REFRESH_ACTIVATED" in log,
                                          f"refresh did not activate for {query!r}")
                    require("FEEDBACK_REFRESH_ACTIVATED true" in activation, f"refresh command received no host for {query!r}")
                    marker = f"FEEDBACK_RENDER {state['launcherScreen']} Refresh started"
                    retired = f"FEEDBACK_RETIRE {state['launcherScreen']} Refresh started"
                    rendered = wait_for(lambda: runtime_log()[start:], lambda log: marker in log,
                                        f"refresh toast did not render for {query!r}")
                    require(rendered.index("FEEDBACK_REFRESH_ACTIVATED") < rendered.index(marker), "toast preceded activation")
                    operation("launch", "close")
                    wait(lambda s: not s["launcherMode"], "launcher did not close")
                    operation("launch", "retired", "false")
                    log = wait_for(lambda: runtime_log()[start:], lambda log: warning in log and retired in log,
                                   "command toast did not retire or command host did not warn")
                    require(log.count(warning) == 1, "retired command host warned more than once")
                    require([line.split("FEEDBACK_RENDER ", 1)[1] for line in log.splitlines()
                             if "FEEDBACK_RENDER" in line and ("Refresh started" in line or "Retired feedback" in line)]
                            == [f"{state['launcherScreen']} Refresh started"], "command toast escaped its output or lifetime")
                    print(f"FEEDBACK_PASS: refresh rendered on invoking output and revoked on close for {query!r}")

            def test_launcher():
                missing_hosts = []
                for mode, warnings in (("list", 1), ("grid", 2)):
                    operation("launch", "open")
                    wait(lambda s: s["launcherMode"], "launcher did not open")
                    operation("launch", mode)
                    state = wait(lambda s: s["launcherMode"] == mode and s["actionRect"], f"{mode} action not mounted")
                    point_at(state["actionRect"])
                    # The delegate can report geometry before Wayland delivers the move.
                    wait(lambda s: s["launcherMode"] == mode and s["actionHovered"],
                         f"physical hover did not reach the {mode} action")
                    click()
                    marker = f"FEEDBACK_RENDER {state['launcherScreen']} Launcher {mode}"
                    wait(lambda _: f"FEEDBACK_RESULT_HOST {mode}" in runtime_log(), f"{mode} action did not run")
                    has_host = f"FEEDBACK_RESULT_HOST {mode} true" in runtime_log()
                    if has_host:
                        wait(lambda _: marker in runtime_log(), f"{mode} toast did not render on invoking output")
                        require(sum(f"Launcher {mode}" in line for line in runtime_log().splitlines()
                                    if "FEEDBACK_RENDER" in line) == 1, "result toast escaped its output")
                    operation("launch", "close")
                    wait(lambda s: not s["launcherMode"], "launcher did not close")
                    if not has_host:
                        missing_hosts.append(mode)
                        continue
                    operation("launch", "retired", "false")
                    wait(lambda _: runtime_log().count("Ignoring feedback from a retired result host") == warnings,
                         "retired result host did not warn exactly once")
                    require(not any("Retired feedback" in line for line in runtime_log().splitlines()
                                    if "FEEDBACK_RENDER" in line), "retired host rendered a toast")
                require(not missing_hosts, f"result action received no host: {', '.join(missing_hosts)}")
                grid_retired = f"FEEDBACK_RETIRE {state['launcherScreen']} Launcher grid"
                wait(lambda _: grid_retired in runtime_log(), "grid toast never retired")
                operation("launch", "open")
                wait(lambda s: s["launcherMode"], "calculator launcher did not open")
                operation("launch", "calculator")
                state = wait(lambda s: s["calculatorReady"], "calculator result did not mount")
                operation("launch", "prior")
                prior = f"FEEDBACK_RENDER {state['launcherScreen']} Prior feedback"
                wait(lambda _: prior in runtime_log(), "prior toast did not render")
                start = len(runtime_log().splitlines())
                operation("launch", "activate")
                receipt = f"FEEDBACK_RENDER {state['launcherScreen']} Copied to clipboard"
                closed = f"FEEDBACK_LAUNCHER_CLOSED {state['launcherScreen']}"
                prior_retired = f"FEEDBACK_RETIRE {state['launcherScreen']} Prior feedback"
                lines = wait_for(lambda: runtime_log().splitlines()[start:], lambda lines: any(receipt in line for line in lines),
                                 "queued calculator receipt never rendered")
                rendered = next(i for i, line in enumerate(lines) if receipt in line)
                require(any(closed in line for line in lines[:rendered]), "calculator receipt rendered before launcher close")
                require(any(prior_retired in line for line in lines[:rendered]), "calculator receipt rendered before prior toast retired")
                print("FEEDBACK_PASS: both launcher delegates rendered on their invoking output; retired hosts rejected; calculator receipt survived close")

            def test_combo():
                operation("comboCase", "mount")

                def open_and_search():
                    trigger = wait(lambda s: s["comboTriggerRect"] and not s["comboOpened"], "combo trigger did not mount")
                    point_at(trigger["comboTriggerRect"])
                    click()
                    wait(lambda s: s["comboOpened"], "physical click did not open the combo")
                    operation("comboCase", "search")
                    return wait(lambda s: s["comboRect"], "combo clear button did not mount with search text")

                open_and_search()
                operation("comboCase", "close")
                wait(lambda s: not s["comboOpened"], "hostless combo did not close")
                print("FEEDBACK_PASS: combo accepted physical open and search without a host")
                operation("comboCase", "host")
                for pending in (False, True):
                    opened = open_and_search()
                    point_at(opened["comboRect"])
                    if pending:
                        wait(lambda s: s["comboHovered"] and s["comboPending"] and not s["comboTip"],
                             "clear hover did not create a pending host tooltip")
                    else:
                        wait(lambda s: s["comboHovered"], "physical hover did not reach the combo clear button")
                        hovered = wait(lambda s: s["comboTip"] or s["comboLegacyTip"],
                                       "no tooltip rendered after clear-button hover")
                        require(hovered["comboTip"] == hovered["clearText"] and not hovered["comboLegacyTip"],
                                f"combo popup clear tooltip took the wrong route: {hovered}")
                    operation("comboCase", "close")
                    wait(lambda s: not s["comboOpened"] and not s["comboPending"] and not s["comboTip"],
                         "combo close did not retire its tooltip")
                    send(f"move {width // 2} {height // 2} {width} {height}")
                operation("comboCase", "unmount")
                print("FEEDBACK_PASS: combo popup inherited host and retired its visible and pending clear tooltip")

            def toast_window():
                layers = menu.run(["niri", "msg", "--json", "layers"], env=session_env, capture_output=True).stdout
                return b"atmosphera-toast-" in layers

            def test_about():
                sp.run(["wl-copy", "--clear"], env=session_env, check=True, timeout=2)
                ready = wait(lambda s: s["copyRect"], "standalone About copy button did not become ready")
                point_at(ready["copyRect"])
                click()
                copied = wait(lambda s: s["legacyAboutNotices"] or s["hostAboutNotices"],
                              "About copy did not request feedback")

                def copied_system_info(_):
                    clipboard = sp.run(["wl-paste", "--no-newline"], env=session_env,
                                       capture_output=True, timeout=2).stdout
                    return clipboard.startswith(b"Atmosphera:") and b"System Information" in clipboard

                wait(copied_system_info, "About copy did not transfer system information to the compositor clipboard")
                require(copied["hostAboutNotices"] == 1 and not copied["legacyAboutNotices"]
                        and copied["copyNotice"] and copied["mockAboutToast"] == copied["copyNotice"],
                        f"About copy took the wrong toast route: {copied}")
                require(not toast_window(), "mock About host leaked a native toast window")
                print("FEEDBACK_PASS: standalone About copy populated the clipboard and rendered a mock host toast")

            try:
                if case == "core":
                    test_about()
                    return
                if case in ("command", "launcher", "combo"):
                    wait(lambda s: s["ready"], "feedback fixture did not mount")
                    {"command": test_command, "launcher": test_launcher, "combo": test_combo}[case]()
                    return
                start = wait(lambda s: s["rect"] and s["sharedApi"] and s["ready"], "same placement not mounted in both hosts")
                x, y, w, h = start["rect"]
                send(f"move {int(x + w / 2)} {int(y + h / 2)} {width} {height}")
                wait(lambda s: s["entered"] > start["entered"], "physical hover did not arrive")
                send("button 272 1")
                send("button 272 0")
                wait(lambda s: s["clicked"] > start["clicked"], "physical click did not arrive")
                result = wait(lambda s: (s["islandTip"] and s["islandToast"]) or
                              (s["nativeTip"] and s["legacyIslandNotices"]), "neither feedback route rendered")
                print("FEEDBACK_OBSERVED:", result, flush=True)
                require(result["islandTip"] == result["islandToast"] == "Island feedback"
                        and not result["nativeTip"] and not result["legacyIslandNotices"],
                        "island input escaped the requesting host")
                print("FEEDBACK_PASS: shared placement rendered feedback only inside the invoking mock host")
                def native(operation, expected="true"):
                    reply = call("native", operation)
                    require(reply == expected, f"native {operation}: {reply}")

                native("grid-before-settings")
                grid = wait(lambda s: s["hostTip"], "native tooltip did not become visible")["hostTip"]
                require(grid["rows"] == [["Air quality index", "12"], ["Humidity", "45%"]]
                        and grid["side"] == "bottom" and grid["y"] > 0 and grid["w"] > 100 and grid["h"] > 40, grid)
                native("wide-grid")
                wide = wait(lambda s: s["hostTip"] and s["hostTip"]["w"] > grid["w"], "updated grid did not resize")
                require(wide["hostTip"]["h"] == grid["h"], wide)
                native("stale", "false")
                native("update")
                wait(lambda s: s["hostTip"] and s["hostTip"]["text"] == "<b>Updated</b><br>Second line"
                     and s["hostTip"]["rows"] is None, "native tooltip did not update to rich text")
                native("hide")
                wait(lambda s: not s["hostTip"], "native tooltip did not hide")
                native("pending")
                cancellation = wait(lambda s: s["pendingTipRetired"], "disabled setting did not cancel pending tooltip")
                require(not cancellation["pendingTipRendered"] and not cancellation["hostTip"], "cancelled tooltip rendered")
                native("grid", "false")
                native("enable")
                print("FEEDBACK_PASS: native grid/geometry, live resize, rich text, lease isolation, hide and disabled preference")

                require(not toast_window(), "mock toast opened a native window")
                native("main")
                wait(lambda s: native_toast_retired(output / "shell.log"), "Main toast did not map and retire a native layer")
                wait(lambda s: not toast_window(), "Main toast layer remained on the compositor")
                print("FEEDBACK_PASS: Main toast mapped a native window and expired")

                x, y, w, h = wait(lambda s: s["pillRect"] and all(s["pillRect"][2:]),
                                  "built-in KeepAwake pill did not mount")["pillRect"]
                send(f"move {int(x + w / 2)} {int(y + h / 2)} {width} {height}")
                pill = wait(lambda s: s["pillTip"], "physical built-in pill hover did not render through its host")
                require(pill["pillTip"][0] and pill["pillTip"][1] == "bottom" and not pill["legacyTipVisible"], pill)
                send(f"move {width // 2} {height // 2} {width} {height}")
                wait(lambda s: not s["pillTip"], "built-in pill tooltip did not hide on physical leave")
                print("FEEDBACK_PASS: native KeepAwake BarPill hovered through its own host and hid on leave")

                require(call("cc", "open") == "true", "could not open Control Center")
                x, y, w, h = wait(lambda s: s["ccRect"] and all(s["ccRect"][2:]),
                                  "Control Center KeepAwake button did not mount")["ccRect"]
                send(f"move {int(x + w / 2)} {int(y + h / 2)} {width} {height}")
                cc = wait(lambda s: s["ccTip"] or s["legacyTipVisible"], "Control Center hover did not render")
                require(cc["ccTip"] == pill["pillTip"][0] and not cc["legacyTipVisible"],
                        f"Control Center hover escaped its own host: {cc}")
                require(call("cc", "foreign") == "false", "panel accepted a requester outside its view")
                require(json.loads(call("readback"))["ccTip"] == cc["ccTip"], "foreign request replaced the panel tooltip")
                require(call("cc", "close") == "true", "could not close Control Center")
                wait(lambda s: not s["ccTip"] and not s["ccRect"], "panel close did not retire its tooltip")
                print("FEEDBACK_PASS: native Control Center button used its panel host, rejected foreign requests and retired on close")

                call("openGeneral")
                close = wait(lambda s: s["settingsCloseRect"], "Settings child close control did not mount")
                point_at(close["settingsCloseRect"])
                hovered = wait(lambda s: s["settingsCloseTip"] or s["legacyTipVisible"],
                               "Settings close child did not render a tooltip")
                require(hovered["settingsCloseTip"] and not hovered["legacyTipVisible"], hovered)
                click()
                wait(lambda s: not s["settingsActive"] and not s["settingsCloseTip"],
                     "clicking the Settings child did not close its panel and retire its tooltip")
                print("FEEDBACK_PASS: Settings child close button retired its visible host tooltip on close")
                if case == "all":
                    test_launcher()
                    test_command()
                    test_combo()
            finally:
                active_failure = sys.exc_info()[0] is not None
                try:
                    if process.poll() is None:
                        call("quit")
                    require(process.wait(timeout=8) == 0, "fixture did not exit cleanly")
                    print("FEEDBACK_JOINED: fixture exited cleanly")
                except (AssertionError, sp.SubprocessError) as exc:
                    if not active_failure:
                        raise
                    print(f"FEEDBACK_CLEANUP_FAILED: {exc}", file=sys.stderr)


if __name__ == "__main__":
    src, out, session = parse_guest_args(__doc__)
    session.update({"XDG_RUNTIME_DIR": "/run/user/1000", "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus",
                    "WAYLAND_DISPLAY": "wayland-1"})
    with tempfile.TemporaryDirectory(prefix="feedback-", dir=os.environ["TMPDIR"]) as scratch:
        check(src, out, Path(scratch), session)
