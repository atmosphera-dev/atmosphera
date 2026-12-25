#!/usr/bin/env python3
"""Real pointer input through menu gestures in a private shell in the overlay guest."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import select
import shlex
import shutil
import subprocess as sp
import tempfile
import time

from fixture_profile import without_shell_overrides
from fixture_resources import FixtureResources, settle_child
from plugin_core_probe import FIXTURES, copy_shell_tree, manifest, parse_guest_args, put_json, require


def run(args, **kwargs):
    return sp.run(args, check=True, timeout=8, **kwargs)


@contextmanager
def pointer(source, work, env):
    dev = source / "Scripts/dev"
    # Use the tracked input fixture, not Qt test signals. It sends Wayland
    # virtual pointer events through the real guest compositor.
    protocol = dev / "wlr-virtual-pointer-unstable-v1.xml"
    code = work / "pointer-protocol.c"
    binary = work / "pointer"
    run(["wayland-scanner", "client-header", protocol, work / "virtual-pointer-client.h"])
    run(["wayland-scanner", "private-code", protocol, code])
    flags = shlex.split(run(["pkg-config", "--cflags", "--libs", "wayland-client"],
                            text=True, capture_output=True).stdout)
    run(["cc", "-I", work, dev / "edge-scroll-test-pointer.c", code, *flags, "-o", binary])
    with sp.Popen([binary], env=env, stdin=sp.PIPE, stdout=sp.PIPE, text=True) as process:
        def ack(expected):
            require(select.select([process.stdout], [], [], 5)[0], "pointer reply timeout")
            require(process.stdout.readline().strip() == expected, "pointer request failed")

        def send(command):
            process.stdin.write(command + "\n")
            process.stdin.flush()
            ack("OK")

        try:
            ack("READY")
            yield send
        finally:
            process.stdin.close()
            require(process.wait(timeout=6) == 0, "pointer did not exit cleanly")


def setup(source, work, displays):
    shell = copy_shell_tree(source, work)
    entry = shell / "shell.qml"
    entry.write_text(entry.read_text().replace("ShellRoot {", "ShellRoot {\n  PluginMenuObserver {}", 1))
    shutil.copyfile(FIXTURES / "plugin-menu-observer.qml", shell / "PluginMenuObserver.qml")
    config = work / "config"
    plugin = config / "plugins" / "menu-fixture" / "1.0.0"
    manifest(plugin, "menu-fixture", "1.0.0")
    info = json.loads((plugin / "manifest.json").read_text())
    info["entryPoints"].update(main="Main.qml", barWidget="Bar.qml", settings="Settings.qml",
                               controlCenterWidget="CC.qml", panel="Panel.qml", desktopWidget="Desktop.qml")
    put_json(plugin / "manifest.json", info)
    widget = (FIXTURES / "plugin-menu-bar.qml").read_text()
    # PluginLoader supplies initial screen context only for declarations on
    # the entry file's root. An inherited required screen fails creation.
    pages = {
        "Main": ('import QtQuick\nQtObject { property var views: ({}); property int dispatches: 0; '
                 'property int panelGearGestures: 0; property bool panelGearAdmitted: false }\n'),
        "Bar": widget,
        "CC": widget.replace('property string site: "bar"', 'property string site: "cc"').replace(": 75", ": 45"),
        "Panel": widget.replace('property string site: "bar"', 'property string site: "panel"\n'
                               '  property rect panelWorkArea\n  width: 240\n  height: 130'),
        "Desktop": ('import QtQuick\nimport qs.Modules.DesktopWidgets\n'
                     'DraggableDesktopWidget { required property var pluginApi; id: owner; '
                     'width: tile.implicitWidth + 2 * contentPadding; '
                     'height: tile.implicitHeight + 2 * contentPadding; '
                     'Bar { id: tile; site: "desktop"; pluginApi: owner.pluginApi; screen: owner.screen; '
                    'width: implicitWidth; height: implicitHeight } }\n'),
        "Settings": ('import QtQuick\nimport qs.Widgets\nItem { id: page; required property var pluginApi; '
                     'property bool settingsDirty: false; implicitHeight: 100; '
                     'NButton { anchors.centerIn: parent; text: "Toggle fixture draft"; '
                     'onClicked: page.settingsDirty = !page.settingsDirty } }\n'),
    }
    for name, page in pages.items():
        (plugin / f"{name}.qml").write_text(page)
    put_json(plugin.parent / ".versions.json", {"active": "1.0.0", "previous": None})
    put_json(config / "plugins.json", {"version": 6, "sources": [],
                                       "states": {"menu-fixture": {"enabled": True, "sourceUrl": None}}})
    settings = config / "settings"
    settings.mkdir()
    put_json(settings / "bar.json", {"barType": "floating", "marginHorizontal": 9,
            "widgets": {"left": [{"id": "Clock"}], "center": [{"id": "plugin:menu-fixture"}], "right": []},
            "screenOverrides": [{"name": name, "position": edge}
                                 for name, edge in zip(displays, ("top", "left"))]})
    put_json(settings / "controlCenter.json", {"shortcuts": {"left": [{"id": "plugin:menu-fixture"}]}})
    put_json(settings / "desktopWidgets.json", {"enabled": True, "monitorWidgets": [
        {"name": next(iter(displays)), "widgets": [{"id": "plugin:menu-fixture", "x": 150, "y": 260}]}]})
    cache = work / "cache"
    cache.mkdir()
    put_json(cache / "shell-state.json", {"changelogState": {"lastSeenVersion": "v" + (source / "VERSION").read_text().strip()}})
    return shell, config, cache


def check(source, output, work, session_env):
    close_source_only = os.environ.get("MENU_CLOSE_SOURCE_ONLY") == "1"
    displays = {key: value["logical"] for key, value in sorted(json.loads(run(
        ["niri", "msg", "--json", "outputs"], env=session_env, capture_output=True).stdout).items()) if value["logical"]}
    require(len(displays) == 2 or (close_source_only and len(displays) == 1),
            f"need two active outputs (one is enough for close-source only), got {displays}")
    first, *others = displays
    second = others[0] if others else None
    width = max(d["x"] + d["width"] for d in displays.values())
    height = max(d["y"] + d["height"] for d in displays.values())
    require(min(d["x"] for d in displays.values()) == min(d["y"] for d in displays.values()) == 0,
            f"expected nonnegative zero-origin guest layout: {displays}")
    shell, config, cache = setup(source, work, displays)
    runtime = work / "r"
    runtime.mkdir(mode=0o700)
    env = dict(session_env, XDG_RUNTIME_DIR=str(runtime), WAYLAND_DISPLAY="/run/user/1000/wayland-1",
               PIPEWIRE_RUNTIME_DIR="/run/user/1000", XDG_CONFIG_HOME=str(work / "xdg"),
               XDG_DATA_HOME=str(work / "data"), ATMOSPHERA_CONFIG_DIR=str(config) + "/",
               ATMOSPHERA_CACHE_DIR=str(cache) + "/", ATMOSPHERA_STATE_DIR=str(work / "state") + "/",
               ATMOSPHERA_UPGRADELOG_URL="http://127.0.0.1:9", QT_FORCE_STDERR_LOGGING="1")
    cmd = ["qs", "--no-color", "-p", shell]
    with (output / "shell.log").open("w") as log, pointer(source, work, session_env) as send:
        # The bounded startup process owns this test shell, not any pre-existing shell.
        with sp.Popen(["timeout", "-k", "3s", "85s", *cmd, "-n"], stdout=log, stderr=sp.STDOUT, env=env) as process:
            def call(*args):
                return run([*cmd, "ipc", "call", "menuFixture", *args], env=env,
                           capture_output=True, text=True).stdout.strip()

            def state(display, site="bar"):
                if site == "closeSource":
                    return json.loads(call("closeSourceState", display))
                return json.loads(call("state", display, next(n for n in displays if n != display), site))

            def wait(display, predicate, reason, site="bar"):
                last = None
                end = time.monotonic() + 8
                while time.monotonic() < end:
                    require(process.poll() is None, "test shell exited")
                    try:
                        last = state(display, site)
                    except (sp.CalledProcessError, json.JSONDecodeError):
                        time.sleep(0.15)
                        continue
                    if predicate(last):
                        return last
                    time.sleep(0.10)
                raise AssertionError(f"{display}: {reason}; last={last}")

            def move(rect, dx=0):
                x, y, w, h = rect
                px, py = round(x + w / 2) + dx, round(y + h / 2)
                send(f"move {px} {py} {width} {height}")
                return px, py

            def press(button=272):
                send(f"button {button} 1")
                send(f"button {button} 0")

            def click(rect, button=272):
                pos = move(rect)
                time.sleep(0.12)
                press(button)
                return pos

            def point(rect, fx, fy):
                x, y, w, h = rect
                return [x + w * fx, y + h * fy, 0, 0]

            def bar_target(display, row, fx=0.5, fy=0.5):
                # Qt on Wayland does not know the compositor's layer-surface
                # origin; only the long axis of the bar supplies a usable hint.
                x, y, _, _ = point(row["widget"], fx, fy)
                d = displays[display]
                if row["edge"] == "bottom":
                    y = d["y"] + d["height"] - row["widget"][3] / 2
                if row["edge"] == "right":
                    x = d["x"] + d["width"] - 9 - row["widget"][2] / 2
                return [x, y, 0, 0]

            missing = []
            baseline = os.environ.get("MENU_EXPECT_BASE") == "1"

            def open_menu(display, site="bar", target=None, button=273, content=False):
                before = wait(display, lambda row: row["widget"] and row["ready"],
                              "fixture not on screen with a live placement API", site)
                px, py = click(target or (bar_target(display, before) if site == "bar" else before["widget"]), button)
                gesture = wait(display, lambda row: row["gestures"] == before["gestures"] + 1,
                               "physical click did not reach the plugin", site)
                edge = gesture.get("edge") or "none"
                print(f"MENU_GESTURE: {display} {site}/{edge} physically delivered", flush=True)
                if baseline:
                    require(not gesture["popup"] and not gesture["rows"] and gesture["builds"] == 0, gesture)
                    missing.append((display, site, edge))
                    print(f"MENU_RED: {display} {site}/{edge} has no host-owned rows", flush=True)
                    return None
                menu = wait(display, lambda row: row["popup"] and row["rows"],
                            "M3 host-owned rows missing after a real plugin right-click", site)
                builds = before["builds"] + 1
                require(menu["builds"] == builds and not menu["otherPopup"], menu)
                rows = menu["rows"]
                require(rows[0]["label"] == f"Fixture action {builds}" and rows[0]["checked"] == bool(builds % 2)
                        and not rows[1]["enabled"] and all(r["label"] != "Hidden fixture action" for r in rows), rows[:4])
                require(sum(r["label"] == menu["settingsLabel"] for r in rows) == (0 if content else 1), rows[:5])
                gx, gy = gesture["gesture"]
                wx, wy, ww, wh = before["widget"]
                # Recover the actual source geometry from the input's known
                # output position and the receiving MouseArea's local point.
                menu["inputWidget"] = [px - gx, py - gy, ww, wh]
                tx, ty, tw, th = before["tile"]
                menu["inputTile"] = [px - gx + tx - wx, py - gy + ty - wy, tw, th]
                menu["inputPoint"] = [px, py, 0, 0]
                return menu

            def select_action(display, menu, site="bar"):
                click(menu["rows"][0]["rect"])
                selected = wait(display, lambda row: row["selections"] == menu["selections"] + 1,
                                "physical row click did not dispatch", site)
                require(selected["selected"] == f"item-{menu['builds']}" and selected["closedAtDispatch"]
                        and selected["dispatches"] == menu["dispatches"] + 1 and not selected["popup"], selected)

            def check_edge(menu, edge, anchor):
                x, y, w, h = menu["menu"]
                bx, by, bw, bh = menu["inputWidget"]
                ax, ay, aw, ah = anchor
                inward = {"top": y >= by + bh, "bottom": y + h <= by,
                          "left": x >= bx + bw, "right": x + w <= bx}
                centered = abs((x + w / 2) - (ax + aw / 2)) if edge in ("top", "bottom") else abs(
                    (y + h / 2) - (ay + ah / 2))
                require(inward[edge] and centered <= 3, (edge, menu["menu"], menu["inputWidget"], anchor))

            def check_close_source():
                def observe(predicate, reason):
                    return wait(first, predicate, reason, "closeSource")

                def click_button(key, rect):
                    # Always move after a modal transition; hover by itself can
                    # describe the previous surface/position. Poll for real
                    # input delivery, but issue the actual click exactly once.
                    aimed = rect
                    dx = 0
                    move(aimed)
                    time.sleep(0.12)

                    def aim(row):
                        nonlocal aimed, dx
                        if not row[key]:
                            return False
                        if row[key + "Hovered"] and row[key] == aimed:
                            return True
                        aimed = row[key]
                        dx = 1 - dx
                        move(aimed, dx)
                        return False

                    observe(aim, f"physical pointer did not reach {key}")
                    press()

                expected = {"plugin": "menu-fixture", "instance": False}
                observe(lambda row: row["ready"], "plugin bar fixture not ready")
                require(call("panel", first, first) == "true", "panel request was refused")
                panel = observe(lambda row: row["panelSettled"] and row["gear"], "panel gear did not settle")
                click_button("gear", panel["gear"])
                editor = observe(lambda row: row["editor"] and row["edit"], "default gear did not present Settings")
                require(editor["gearGestures"] == panel["gearGestures"] + 1 and editor["admitted"]
                        and editor["panelSettled"] and editor["editor"] == expected, editor)
                print("CLOSE_SOURCE_CONTROL: physical default gear presented the editor and kept the panel open", flush=True)

                click_button("edit", editor["edit"])
                observe(lambda row: row["dirty"], "physical edit did not make the editor dirty")
                call("armPanelGear", first, "true")
                require(call("requestPanelSettings", first) == "false", "dirty editor did not refuse replacement")
                refused = observe(lambda row: row["discardPending"] and row["cancel"], "no discard prompt")
                require(refused["panelSettled"] and refused["editor"] == expected and not refused["atClose"]
                        and refused["gearGestures"] == editor["gearGestures"] + 1 and not refused["admitted"], refused)
                click_button("cancel", refused["cancel"])
                cancelled = observe(lambda row: not row["discardPending"], "physical Cancel did not dismiss the prompt")
                require(cancelled["dirty"] and cancelled["panelSettled"] and cancelled["editor"] == expected
                        and not cancelled["atClose"], cancelled)
                print("CLOSE_SOURCE_CONTROL: dirty refusal and physical Cancel kept the panel and draft", flush=True)

                click_button("edit", cancelled["edit"])
                observe(lambda row: not row["dirty"], "fixture draft did not clear")
                require(call("closePopup", first) == "true", "could not close the clean control editor")
                panel = observe(lambda row: row["panelSettled"] and row["gear"] and not row["editor"],
                                "panel not ready for opt-in gear")
                click_button("gear", panel["gear"])
                editor = observe(lambda row: row["editor"] == expected, "physical opt-in gear did not present Settings")
                require(editor["gearGestures"] == panel["gearGestures"] + 1 and editor["admitted"], editor)
                print("CLOSE_SOURCE_PRESENTED: physical opt-in gear presented the plugin-wide editor", flush=True)
                closed = observe(lambda row: not row["panelOpen"], "presented editor did not close the requesting panel")
                require(closed["atClose"] == expected and closed["editor"] == expected,
                        f"panel began closing before its editor was opened, or closure dismissed the editor: {closed}")
                print("CLOSE_SOURCE_PASS: editor was already opened when panel closure began and stayed open", flush=True)

            with FixtureResources() as resources:
                resources.defer(settle_child, "menu shell", process, request=lambda: call("quit"), timeout=95)
                if close_source_only:
                    check_close_source()
                    return
                for display in displays:
                    ready = wait(display, lambda row: row["widget"] and row["clock"] and row["shared"],
                                 "two views did not share their placed API")
                    click(ready["clock"], 273)
                    legacy = wait(display, lambda row: row["popup"] and row["rows"],
                                  "legacy Clock's real pointer click did not render any rows")
                    require(not legacy["otherPopup"], "legacy Clock leaked across outputs")
                    print(f"MENU_CONTROL: {display} legacy Clock rendered {len(legacy['rows'])} rows", flush=True)
                    d = displays[display]
                    click([d["x"] + d["width"] // 2, d["y"] + d["height"] * 3 // 4, 0, 0])
                    wait(display, lambda row: not row["popup"], "outside click did not dismiss Clock")

                for display, edge, mode in ((first, "top", "view"), (second, "left", "view"),
                                            (first, "bottom", "tile"), (second, "right", "point")):
                    if state(display)["edge"] != edge:
                        require(call("edge", display, edge) == "true", "screen override was refused")
                    ready = wait(display, lambda row: row["widget"] and row["edge"] == edge, "wrong edge")
                    content = mode == "point"
                    call("mode", display, "bar", mode, str(content).lower(), "false")
                    target = bar_target(display, ready, 0.63, 0.68) if mode == "point" else None
                    menu = open_menu(display, target=target, content=content)
                    if menu:
                        check_edge(menu, edge, menu["input" + mode.title().replace("View", "Widget")])
                        click(menu["rows"][1]["rect"])
                        require(state(display)["popup"] and state(display)["selections"] == menu["selections"],
                                "disabled row dispatched or dismissed")
                        select_action(display, menu)
                        print(f"MENU_PASS: {display} {edge}/{mode}, checked and disabled rows; callback after closure", flush=True)

                if not baseline:
                    call("enableIconForms", first)
                    menu = open_menu(first)
                    icons = json.loads(call("icons", first))
                    calendar = icons.get("Icon key")
                    require(calendar and calendar[0] == "C" and icons.get("Icon resolved") == calendar
                            and icons.get("Icon action") == calendar and icons.get("Icon override") == calendar,
                            f"M3 menu icon forms lost: {icons}")
                    deadline = time.monotonic() + 3
                    while icons.get("Icon source") != ["svg", "noctalia.svg", "ready"] and time.monotonic() < deadline:
                        time.sleep(0.05)
                        icons = json.loads(call("icons", first))
                    require(icons["Icon source"] == ["svg", "noctalia.svg", "ready"]
                            and icons["Icon suppressed"] is None and icons["Icon reserved"] is None, icons)
                    select_action(first, menu)
                    call("reload")
                    wait(first, lambda row: row["widget"] and row["gestures"] == 0, "plugin did not reload")
                    print("MENU_PASS: rendered key, resolved, SVG source and action fallback icons", flush=True)

                for change in ("move", "reload"):
                    menu = open_menu(first)
                    if menu:
                        old = menu["rows"][0]["rect"]
                        if change == "move":
                            require(call("edge", first, "top") == "true", "could not move the bar")
                            wait(first, lambda row: row["edge"] == "top", "bar did not move")
                        else:
                            call("reload")
                            wait(first, lambda row: row["widget"] and row["gestures"] == 0, "plugin did not reload")
                        wait(first, lambda row: not row["popup"], f"{change} did not dismiss menu")
                        click(old)
                        require(state(first)["dispatches"] == (0 if change == "reload" else menu["dispatches"]),
                                f"{change} dispatched a stale callback")
                        print(f"MENU_PASS: {change} dismissed stale rows without dispatch", flush=True)

                call("controlCenter", first)
                menu = open_menu(first, "cc")
                if menu:
                    select_action(first, menu, "cc")
                    print("MENU_PASS: Control Center callback", flush=True)
                call("controlCenter", first)
                # The CC's Top-layer window owns input until its close completes.
                desktop = wait(first, lambda row: row["widget"] and row["ready"] and not row["ccVisible"],
                               "desktop fixture not ready or Control Center still visible", "desktop")
                target = point(desktop["widget"], 0.26, 0.55)
                click(target, 273)
                legacy = wait(first, lambda row: row["rows"], "legacy desktop right-click did not render", "desktop")
                wrapper_rows = [row["label"] for row in legacy["rows"]]
                require(len(wrapper_rows) >= 2 and wrapper_rows.count(desktop["settingsLabel"]) == 1, legacy)
                click([400, 400, 0, 0])
                wait(first, lambda row: not row["popup"], "legacy desktop menu did not dismiss", "desktop")
                print("MENU_CONTROL: legacy desktop wrapper rendered its own rows", flush=True)

                menu = open_menu(first, "desktop", target, 272)
                if baseline:
                    click(target, 273)
                    menu = wait(first, lambda row: row["rows"], "legacy wrapper menu did not reopen", "desktop")
                else:
                    require([row["label"] for row in menu["rows"][2:]] == wrapper_rows, menu)
                    select_action(first, menu, "desktop")
                    menu = open_menu(first, "desktop", target, 272)
                click(next(row["rect"] for row in menu["rows"] if row["label"] == menu["settingsLabel"]))
                placed = wait(first, lambda row: row["editor"], "desktop Settings did not open an editor", "desktop")
                require(placed["editor"] == {"plugin": "menu-fixture", "instance": True, "target": True,
                                             "desktopOwner": True}, placed)
                require(call("closePopup", first) == "true", "could not close the clean placed editor")
                wait(first, lambda row: not row["popup"], "placed editor did not close", "desktop")
                if not baseline:
                    print("MENU_PASS: desktop composition, callback after closure, and placed Settings editor", flush=True)

                click(point(desktop["widget"], 0.74, 0.55))
                gear = wait(first, lambda row: row["gearGestures"] == desktop["gearGestures"] + 1,
                            "physical desktop gear click did not arrive", "desktop")
                if baseline:
                    require(not gear["popup"] and not gear["editor"], gear)
                    print("MENU_CONTROL: baseline desktop gear reached the fixture without an editor", flush=True)
                else:
                    wide = wait(first, lambda row: row["editor"], "explicit desktop Settings did not open an editor", "desktop")
                    require(wide["editor"] == {"plugin": "menu-fixture", "instance": False, "target": False,
                                               "desktopOwner": False}, wide)
                    require(call("closePopup", first) == "true", "could not close the clean plugin-wide editor")
                    wait(first, lambda row: not row["popup"], "plugin-wide editor did not close", "desktop")
                    print("MENU_PASS: explicit desktop gear opened plugin-wide Settings", flush=True)

                call("panelsWithoutBar", "true")
                require(call("hideBar", first) == "true", "could not make a barless output")
                wait(second, lambda row: not row["widget"], "other output still has a bar")
                require(call("panel", first, second) == "true", "plugin panel request did not open")
                panel = wait(second, lambda row: row["widget"] and row["panelSettled"],
                             "panel fixture did not settle on screen", "panel")
                require(not panel["legacyHost"] and not panel["trayLoaded"], panel)
                call("mode", second, "panel", "point", "true", "true")
                menu = open_menu(second, "panel", content=True)
                if menu:
                    x, y, w, h = menu["menu"]
                    d = displays[second]
                    ax, ay, aw, ah = menu["workArea"]
                    require(d["x"] + ax <= x and d["y"] + ay <= y and x + w <= d["x"] + ax + aw
                            and y + h <= d["y"] + ay + ah, (d, menu["menu"], menu["workArea"]))
                    select_action(second, menu, "panel")
                    print("MENU_PASS: constrained barless panel callback and work-area fit", flush=True)
                require(call("closePanel", first, second) == "true", "could not close the test panel")

                # A desktop-widget output can be barless even when regular panels are disallowed.
                call("panelsWithoutBar", "false")
                require(call("hideBar", second) == "true", "could not make the desktop output barless")
                wait(first, lambda row: not row["widget"] and not row["legacyHost"],
                     "desktop output still has a bar or a legacy popup host")
                menu = open_menu(first, "desktop", target, 272)
                if menu:
                    require(not menu["clock"] and not menu["legacyHost"] and not menu["trayLoaded"], menu)
                    require([row["label"] for row in menu["rows"][2:]] == wrapper_rows, menu)
                    select_action(first, menu, "desktop")
                    menu = open_menu(first, "desktop", target, 272)
                    click(next(row["rect"] for row in menu["rows"] if row["label"] == menu["settingsLabel"]))
                    placed = wait(first, lambda row: row["editor"], "barless composed Settings did not open", "desktop")
                    require(placed["editor"] == {"plugin": "menu-fixture", "instance": True, "target": True,
                                                 "desktopOwner": True} and not placed["legacyHost"], placed)
                    require(call("closePopup", first) == "true", "could not close the placed barless editor")
                    print("MENU_PASS: desktop-only output rendered composed rows and placed settings without legacy popups",
                          flush=True)

                if baseline:
                    require(not missing, f"M3 host-owned rows missing after a real plugin right-click: {missing}")


if __name__ == "__main__":
    source, output, env = parse_guest_args(__doc__)
    env = dict(without_shell_overrides(), **env)
    env.update(XDG_RUNTIME_DIR="/run/user/1000", WAYLAND_DISPLAY="wayland-1", QT_QPA_PLATFORM="wayland",
               DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/1000/bus")
    with tempfile.TemporaryDirectory(prefix="menu-") as work:
        check(source, output, Path(work), env)
    log = (output / "shell.log").read_text(errors="replace")
    require(not any('Binding loop detected for property "current"' in line and "PopupMenuWindow.qml" in line
                    for line in log.splitlines()), "Closing an invalidated plugin menu must not reenter its validity binding")
