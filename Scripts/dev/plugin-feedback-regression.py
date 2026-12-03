#!/usr/bin/env python3
"""Real shell and mock host, sharing an API without sharing feedback."""

from importlib.machinery import SourceFileLoader
import json
import os
from pathlib import Path
import re
import subprocess as sp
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
    displays = json.loads(menu.run(["niri", "msg", "--json", "outputs"], env=session_env, capture_output=True).stdout)
    screens = [item["logical"] for item in displays.values() if item["logical"]]
    width = max(s["x"] + s["width"] for s in screens)
    height = max(s["y"] + s["height"] for s in screens)
    require(min(s["x"] for s in screens) == min(s["y"] for s in screens) == 0, "expected zero-origin guest layout")
    shell = copy_shell_tree(source, work)
    entry = shell / "shell.qml"
    entry.write_text(entry.read_text().replace("ShellRoot {", "ShellRoot {\n  PluginFeedbackObserver {}", 1))
    (shell / "PluginFeedbackObserver.qml").write_bytes((FIXTURES / "plugin-feedback-observer.qml").read_bytes())
    config, cache, runtime = (work / name for name in ("config", "cache", "r"))
    cache.mkdir()
    runtime.mkdir(mode=0o700)
    plugin = config / "plugins/feedback-fixture/1.0.0"
    manifest(plugin, "feedback-fixture", "1.0.0")
    info = json.loads((plugin / "manifest.json").read_text())
    info["entryPoints"]["barWidget"] = "View.qml"
    put_json(plugin / "manifest.json", info)
    (plugin / "View.qml").write_bytes((FIXTURES / "plugin-feedback-view.qml").read_bytes())
    put_json(plugin.parent / ".versions.json", {"active": "1.0.0", "previous": None})
    put_json(config / "plugins.json", {"version": 6, "sources": [], "states": {"feedback-fixture": {"enabled": True}}})
    settings = config / "settings"
    settings.mkdir()
    put_json(settings / "bar.json", {"position": "top", "widgets": {"left": [], "center": [{"id": "plugin:feedback-fixture"}], "right": []}})
    put_json(cache / "shell-state.json", {"changelogState": {"lastSeenVersion": "v" + (source / "VERSION").read_text().strip()}})
    env = dict(session_env, XDG_RUNTIME_DIR=str(runtime), WAYLAND_DISPLAY="/run/user/1000/wayland-1",
               PIPEWIRE_RUNTIME_DIR="/run/user/1000", XDG_CONFIG_HOME=str(work / "xdg"),
               XDG_DATA_HOME=str(work / "data"), ATMOSPHERA_CONFIG_DIR=str(config) + "/",
               ATMOSPHERA_CACHE_DIR=str(cache) + "/", ATMOSPHERA_STATE_DIR=str(work / "state") + "/",
               ATMOSPHERA_UPGRADELOG_URL="http://127.0.0.1:9", QT_FORCE_STDERR_LOGGING="1", LC_ALL="C.UTF-8")
    cmd = ["qs", "--no-color", "-p", shell]
    with (output / "shell.log").open("w") as log, menu.pointer(source, work, session_env) as send:
        with sp.Popen(["timeout", "-k", "4s", "35s", *cmd, "-n"], stdout=log, stderr=sp.STDOUT,
                      env=dict(env, WAYLAND_DEBUG="client")) as process:
            def call(method, *args):
                return menu.run([*cmd, "ipc", "call", "feedbackFixture", method, *args], env=env,
                                capture_output=True, text=True).stdout.strip()

            def wait(predicate, reason):
                last = None
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    require(process.poll() is None, "shell exited before feedback case")
                    try:
                        reply = call("readback")
                        last = json.loads(reply)
                    except sp.CalledProcessError as exc:
                        last = f"IPC {exc.returncode}: {exc.stderr}"
                        time.sleep(0.15)
                        continue
                    except json.JSONDecodeError:
                        last = f"IPC reply: {reply!r}"
                        time.sleep(0.15)
                        continue
                    if predicate(last):
                        return last
                    time.sleep(0.10)
                raise AssertionError(f"{reason}: {last}")

            try:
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

                def toast_window():
                    layers = menu.run(["niri", "msg", "--json", "layers"], env=session_env, capture_output=True).stdout
                    return b"atmosphera-toast-" in layers

                require(not toast_window(), "mock toast opened a native window")
                native("main")
                wait(lambda s: native_toast_retired(output / "shell.log"), "Main toast did not map and retire a native layer")
                wait(lambda s: not toast_window(), "Main toast layer remained on the compositor")
                print("FEEDBACK_PASS: Main toast mapped a native window and expired")
            finally:
                if process.poll() is None:
                    call("quit")
                require(process.wait(timeout=8) == 0, "fixture did not exit cleanly")


if __name__ == "__main__":
    src, out, session = parse_guest_args(__doc__)
    session.update({"XDG_RUNTIME_DIR": "/run/user/1000", "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus",
                    "WAYLAND_DISPLAY": "wayland-1"})
    with tempfile.TemporaryDirectory(prefix="feedback-", dir=os.environ["TMPDIR"]) as scratch:
        check(src, out, Path(scratch), session)
