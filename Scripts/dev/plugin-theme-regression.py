#!/usr/bin/env python3
"""Drive the mounted theme consumer in a fresh Quickshell profile per case."""

import argparse
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import time

from PIL import Image

from fixture_profile import without_shell_overrides
from fixture_resources import FixtureResources
from guest_profile import activate_profile, profile_argument
from plugin_core_probe import FIXTURES, copy_shell_tree, manifest, parse_guest_args, put_json, require
from plugin_construction_fixture import observe_entry
from qml_probe import inject_probe, probe_owner_path


CASES = ("palette", "scale", "island", "facades", "lock-fallback", "core", "cold-catalog")
FIRST, SECOND = "#235783", "#de9033"
SENTINEL = "#131415"


def install_fixture(config, shell):
    plugin = config / "plugins/m6b-fixture/1.0.0"
    manifest(plugin, "m6b-fixture", "1.0.0")
    info = json.loads((plugin / "manifest.json").read_text())
    info["entryPoints"]["barWidget"] = "Bar.qml"
    put_json(plugin / "manifest.json", info)
    shutil.copyfile(FIXTURES / "plugin-theme-swatch.qml", plugin / "Bar.qml")
    (plugin / "Main.qml").write_text("import QtQuick\nItem { required property var pluginApi; property var bars: ({}) }\n")
    put_json(plugin.parent / ".versions.json", {"active": "1.0.0", "previous": None})
    put_json(config / "plugins.json", {"version": 6, "sources": [], "states": {"m6b-fixture": {"enabled": True}}})
    for name in ("observer", "local-host", "style"):
        filename = "ThemeFixture" + "".join(piece.title() for piece in name.split("-")) + ".qml"
        shutil.copyfile(FIXTURES / f"plugin-theme-{name}.qml.in", shell / filename)
    owner = probe_owner_path(shell)
    owner.write_text(inject_probe(owner.read_text(), "ThemeFixtureObserver {}"))


def instrument(shell, relative, replacements):
    path = shell / relative
    text = path.read_text()
    for before, after in replacements:
        require(text.count(before) == 1, f"Fixture hook not unique: {relative}: {before}")
        text = text.replace(before, after, 1)
    path.write_text(text)


def wire_observations(shell):
    instrument(shell, "Services/UI/PanelService.qml", [
        ("property var lockScreen: null", "property var lockScreen: null\n  property Item m6bLockView\n  property Item m6bDesktop")])
    instrument(shell, "Modules/LockScreen/LockScreen.qml", [
        ("view = inst;", "view = inst;\n                    PanelService.m6bLockView = inst;")])
    instrument(shell, "Modules/DesktopWidgets/Widgets/DesktopAppShortcut.qml", [
        ("import qs.Widgets\n", "import qs.Widgets\nimport qs.Services.UI as M6bUI\n"),
        ("  id: root\n", "  id: root\n  Component.onCompleted: M6bUI.PanelService.m6bDesktop = root\n")])
    instrument(shell, "Modules/Bar/Widgets/MediaMini.qml", [
        ("  id: root\n", "  id: root\n  readonly property Canvas m6bRing: isVertical ? m6bVerticalRing : progressRing\n"),
        ("\n        ProgressRing {\n", "\n        ProgressRing {\n          id: m6bVerticalRing\n")])


def install_catalog(config, catalog, plugin_id):
    source = catalog / plugin_id
    info = json.loads((source / "manifest.json").read_text())
    require(info["id"] == plugin_id and "barWidget" in info["entryPoints"], "Expected a real catalog bar plugin")
    install_plugin(config, source, info)
    if plugin_id == "2-in-1-tools":
        entry = config / "plugins" / plugin_id / info["version"] / info["entryPoints"]["barWidget"]
        anchor = 'Component.onCompleted: backend?.refreshTransform(outputName, pluginApi?.settingsContext)'
        text = entry.read_text()
        require(text.count(anchor) == 1, "Catalog construction probe anchor changed; review the pin")
        entry.write_text(text.replace(anchor, 'Component.onCompleted: {\n        backend?.refreshTransform(outputName, pluginApi?.settingsContext);\n    }', 1))
        observe_entry(entry, "    id: root", "    Component.onCompleted: {",
                      theme_binding="readonly property var theme: pluginApi?.theme ?? null")


def install_plugin(config, source, info):
    plugin_id = info["id"]
    target = config / "plugins" / plugin_id / info["version"]
    shutil.copytree(source, target)
    put_json(target.parent / ".versions.json", {"active": info["version"], "previous": None})
    info = json.loads((config / "plugins.json").read_text())
    info["states"][plugin_id] = {"enabled": True}
    put_json(config / "plugins.json", info)


def prepare(source, work, case, catalog=None, plugin=None, edge="top", dark=True, ratio=1):
    shell = copy_shell_tree(source, work)
    config, cache, runtime = (work / name for name in ("config", "cache", "r"))
    runtime.mkdir(mode=0o700)
    cache.mkdir()
    settings = config / "settings"
    settings.mkdir(parents=True)
    (config / "colorschemes").mkdir()
    install_fixture(config, shell)
    wire_observations(shell)
    if case in ("facades", "lock-fallback"):
        # Rehearse the bundled manifest's 0.14 floor without changing the shell pin.
        (shell / "VERSION").write_text("0.14.0\n")
        bundled = shell / "builtin/plugins/demo-custom-lockscreen"
        install_plugin(config, bundled, json.loads((bundled / "manifest.json").read_text()))
        installed = config / "plugins/demo-custom-lockscreen" / json.loads((bundled / "manifest.json").read_text())["version"]
        observe_entry(installed / "LockScreenView.qml", "  property var pluginApi: null", "\n  Component.onCompleted: {")
        observe_entry(installed / "Settings.qml", "  property var pluginApi: null")
    if case == "lock-fallback":
        external = work / "lock-preview-fixture"
        info = {"id": external.name, "name": "Third-party Lock Preview Fixture", "version": "1.0.0",
                "description": "Shell preview fallback proof", "author": "Fixture",
                "minAtmospheraVersion": "0.0.0", "entryPoints": {"lockScreen": "LockScreenView.qml"},
                "metadata": {"settingsSchema": {"version": 1, "fields": {}}}}
        external.mkdir()
        put_json(external / "manifest.json", info)
        (external / "LockScreenView.qml").write_text('''import QtQuick
Text {
  text: "Third-party lock preview"
  required property var pluginApi
  required property var lockContext
  required property var lockScreenApi
  required property var screen
}
''')
        install_plugin(config, external, info)
    left = [{"id": "plugin:m6b-fixture"}]
    if case in ("core", "pixels"):
        # Keep the sample at the same output origin even when the trailing
        # theme probe takes its different, no-theme sentinel width on base.
        left.insert(0, {"id": "MediaMini", "showProgressRing": True, "showAlbumArt": False,
                        "hideWhenIdle": False, "hideMode": "always", "showVisualizer": False, "scrollingMode": "none"})
        put_json(settings / "desktopWidgets.json", {"enabled": True, "monitorWidgets": [{"name": "@main",
                 "widgets": [{"id": "AppShortcut", "customLabel": "Theme parity", "showLabel": True,
                              "iconType": "theme", "iconSource": "utilities-terminal", "blendStrength": 1, "x": 150, "y": 150}]}]})
    if catalog is not None:
        (shell / "VERSION").write_text("0.14.0\n")
        install_catalog(config, catalog, plugin)
        placement = {"id": "plugin:" + plugin}
        if plugin == "2-in-1-tools":
            placement["instanceSettings"] = {"buttonBehavior": "manual-rotate"}
        left.append(placement)
    put_json(settings / "general.json", {"animationDisabled": True, "scaleRatio": ratio, "radiusRatio": 1, "iRadiusRatio": 1,
             "lockScreenPlugin": "demo-custom-lockscreen", "lockScreenAnimations": False})
    put_json(settings / "bar.json", {"position": edge, "widgets": {"left": left, "center": [], "right": []}})
    put_json(settings / "colorSchemes.json", {"darkMode": dark, "useWallpaperColors": False})
    put_json(cache / "shell-state.json", {"changelogState": {"lastSeenVersion": "v" + (shell / "VERSION").read_text().strip()}})
    schemes = json.loads((source / "Assets/ColorScheme/MacOS/MacOS.json").read_text())
    for name, color in (("first", FIRST), ("second", SECOND)):
        for variant in ("dark", "light"):
            schemes[variant]["mPrimary"] = color
        put_json(work / (name + ".json"), schemes)
    return shell, dict(XDG_RUNTIME_DIR=str(runtime), WAYLAND_DISPLAY="/run/user/1000/wayland-1",
                       PIPEWIRE_RUNTIME_DIR="/run/user/1000", XDG_CONFIG_HOME=str(work / "xdg"),
                       XDG_DATA_HOME=str(work / "data"), ATMOSPHERA_CONFIG_DIR=str(config) + "/",
                       ATMOSPHERA_CACHE_DIR=str(cache) + "/", ATMOSPHERA_STATE_DIR=str(work / "state") + "/",
                       ATMOSPHERA_UPGRADELOG_URL="http://127.0.0.1:9", QT_FORCE_STDERR_LOGGING="1",
                       DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/1000/bus", LC_ALL="C.UTF-8",
                        M6B_CASE=case, M6B_CATALOG_PLUGIN=plugin or "",
                        M6B_HAS_PROJECTION=str(int((source / "Services/Theming/PluginThemeSource.qml").exists())))


class Probe:
    def __init__(self, command, env, process, work, output):
        self.command, self.env, self.process, self.work, self.output = command, env, process, work, output

    def ipc(self, method, *args):
        reply = sp.run([*self.command, "ipc", "call", "m6bFixture", method, *map(str, args)],
                       env=self.env, capture_output=True, text=True, check=True, timeout=6)
        return reply.stdout.strip()

    def wait(self, predicate, label):
        deadline = time.monotonic() + 20
        state = None
        while time.monotonic() < deadline and self.process.poll() is None:
            try:
                state = json.loads(self.ipc("readback"))
            except (sp.CalledProcessError, json.JSONDecodeError):
                time.sleep(0.1)
                continue
            if predicate(state):
                put_json(self.output / (label + ".json"), state)
                return state
            time.sleep(0.1)
        raise AssertionError(f"Missing {label}: {state}")

    def apply(self, scheme, color, animate=False):
        self.ipc("scheme", self.work / (scheme + ".json"), str(animate).lower())
        return self.wait(lambda row: row["mounted"] and row["palette"] == color and not row["transitioning"]
                         and row["native"]["color"] == (color if row["runtimeTheme"] else SENTINEL), scheme)

    def capture(self, name, label):
        path = self.output / (label + ".png")
        require(self.ipc("grab", name, path) == "true", f"capture refused for {name}")
        row = self.wait(lambda row: row["capture"] == str(path), label + "-painted")
        return path, row

    def swatch(self, name, label, color):
        path, state = self.capture(name, label)
        row = state[name]
        with Image.open(path) as image:
            pixel = image.convert("RGBA").getpixel((image.width // 2, image.height // 2))
        require(pixel == (*bytes.fromhex(color.removeprefix("#")), 255), f"{name} painted {pixel}, expected {color}")
        require(row["visible"] and row["color"] == color, f"{name} assigned the wrong swatch color")


def palette(probe, has_theme):
    probe.apply("first", FIRST)
    probe.swatch("native", "palette-before", FIRST if has_theme else SENTINEL)
    probe.apply("second", SECOND)
    probe.swatch("native", "palette-after", SECOND if has_theme else SENTINEL)
    if has_theme:
        row = probe.apply("first", FIRST, animate=True)
        require(any(frame not in (FIRST, SECOND) for frame in row["native"]["frames"]), "No projected transition frame reached the consumer")
        probe.swatch("native", "palette-after-transition", FIRST)
    return has_theme


def scale_matches(row, scale, radius, input_radius, has_theme):
    token = 11
    margin = math.floor(9 * scale + 0.5)
    border = max(1, math.floor(2 * scale + 0.5))
    if not row["mounted"] or row["style"] != [scale, margin, margin * 2, border, radius, input_radius, token]:
        return False
    expected = (margin, margin * 2, border, radius, input_radius, token, token * scale) if has_theme else (3, 6, 1, 2, 2, 7, 7)
    view = row["native"]
    observed = tuple(view[key] for key in ("margin", "doubleMargin", "border", "radius", "inputRadius", "font", "scaledText"))
    return observed == expected and view["paintedWidth"] == view["width"] == 32 + expected[1]


def scale(probe, has_theme):
    probe.wait(lambda row: scale_matches(row, 1, 8, 8, has_theme), "initial-scale")
    probe.ipc("scale", 1.35)
    probe.wait(lambda row: scale_matches(row, 1.35, 8, 8, has_theme), "scaled")
    probe.ipc("radii", 0.75, 1.5)
    probe.wait(lambda row: scale_matches(row, 1.35, 6, 12, has_theme), "radiused")
    return has_theme


def island(probe, has_theme):
    probe.apply("first", FIRST)
    probe.ipc("mount")
    baseline = probe.wait(lambda row: row["mounted"] and all(row[name] and row[name]["visible"] for name in ("a", "b")), "three-mounted")
    require(baseline["providers"] == ["#3a7190", 1.5, "#8b415e", 0.75], "Islands did not receive distinct inputs")
    for name, color in (("native", FIRST), ("a", "#3a7190"), ("b", "#8b415e")):
        probe.swatch(name, f"{name}-initial", color if has_theme else SENTINEL)
    probe.ipc("changeIsland")
    changed = probe.wait(lambda row: row["mounted"] and row["providers"] == ["#b25427", 2, "#8b415e", 0.75], "local-change")
    require(changed["native"] == baseline["native"] and changed["b"] == baseline["b"], "Changing A leaked to a second host")
    probe.swatch("a", "a-updated", "#b25427" if has_theme else SENTINEL)
    native_changed = probe.apply("second", SECOND)
    require(native_changed["a"] == changed["a"] and native_changed["b"] == changed["b"], "Changing native leaked to an island")
    if has_theme:
        require(baseline["separate"] and changed["separate"] and native_changed["separate"], "Theme identities are not isolated")
        require(changed["screen"] and changed["a"]["layout"] == [42, 40, 21] and changed["b"]["layout"] == [26, 24, 13], "Native connector escaped the local layout")
        require([baseline["a"]["margin"], changed["a"]["margin"], changed["b"]["margin"]] == [14, 18, 7], "Local scale did not reach the right consumers")
    return has_theme


def facades(probe, has_theme):
    require(has_theme, "Native runtime has no theme")
    probe.apply("first", FIRST)
    require(probe.ipc("openSettings") == "true", "Bundled plugin Settings session refused")
    probe.wait(lambda row: row["facades"]["settingsVisible"] and row["facades"]["scoped"], "settings-loaded")
    probe.wait(lambda row: row["facades"]["previewReady"], "lock-preview-ready")
    probe.ipc("previewLock")
    for scheme, color in (("first", FIRST), ("second", SECOND)):
        probe.apply(scheme, color)
        before = probe.wait(lambda row: row["facades"]["lockVisible"] and row["facades"]["scoped"] and row["facades"]["same"]
                            and row["facades"]["constructed"]
                            and row["facades"]["colors"] == [color] * 4, "facades-" + scheme)
    probe.ipc("closeSettings")
    probe.wait(lambda row: not row["facades"]["settingsVisible"], "fixture-settings-closed")
    require(probe.ipc("enableLockPlugin", "false") == "true", "Disable refused during preview")
    probe.wait(lambda row: not row["facades"]["pluginReady"] and not row["facades"]["previewActive"],
               "retired-generation-closes-open-preview")
    probe.ipc("showPicker", "true")
    probe.wait(lambda row: row["facades"]["pickerOpen"] and not row["facades"]["pickerHasPlugin"], "picker-before-publication")
    require(probe.ipc("enableLockPlugin", "true") == "true", "Enable refused with open picker")
    ready = probe.wait(lambda row: row["facades"]["pickerOpen"] and row["facades"]["pickerHasPlugin"], "open-picker-follows-ready")
    require(ready["facades"]["generation"] > before["facades"]["generation"], "Enable did not select a fresh generation")
    probe.ipc("showPicker", "false")
    probe.ipc("showPicker", "true")
    probe.wait(lambda row: row["facades"]["pickerOpen"] and row["facades"]["pickerHasPlugin"], "reopened-picker-sees-ready")
    require(probe.ipc("enableLockPlugin", "false") == "true", "Disable refused with open picker")
    probe.wait(lambda row: row["facades"]["pickerOpen"] and not row["facades"]["pickerHasPlugin"], "open-picker-follows-retirement")
    require(probe.ipc("enableLockPlugin", "true") == "true", "Re-enable refused with open picker")
    ready = probe.wait(lambda row: row["facades"]["pickerOpen"] and row["facades"]["pickerHasPlugin"], "open-picker-follows-next-ready")
    probe.ipc("showPicker", "false")
    probe.ipc("previewLock")
    probe.wait(lambda row: row["facades"]["lockVisible"] and row["facades"]["generation"] == ready["facades"]["generation"],
               "reopened-preview-sees-current-generation")
    probe.ipc("previewFallback")
    probe.wait(lambda row: row["facades"]["fallbackVisible"], "lock-fallback-without-plugin-facade")
    require("ENTRY_CONSTRUCTION_REPOINT" not in (probe.output / "shell.log").read_text(), "Lock/Settings API was reassigned")
    return True


def dismiss_preview(probe, label):
    probe.wait(lambda row: row["facades"]["previewFocused"], label + "-focus")
    sp.run(["wtype", "-k", "Escape"], env=probe.env, check=True, timeout=6)
    probe.wait(lambda row: not row["facades"]["previewActive"], label)


def lock_fallback(probe, has_theme):
    require(has_theme, "Native runtime has no theme")
    for key in ("demo-custom-lockscreen", "lock-preview-fixture"):
        prove_preview_fallback(probe, key)
    return True


def prove_preview_fallback(probe, key):
    def phase(row, expected, installed):
        state = row["facades"]
        return (state["selected"] == key and state["selectedPhase"] == expected
                and state["selectedInstalled"] == installed and state["selectedApi"] == (expected == "ready"))

    def fallback(expected, label, installed=True):
        probe.wait(lambda row: phase(row, expected, installed), f"{key}-{label}-before-preview")
        probe.ipc("previewLock")
        probe.wait(lambda row: phase(row, expected, installed) and row["facades"]["builtinPreviewVisible"],
                   f"{key}-{label}-builtin-visible")
        dismiss_preview(probe, f"{key}-{label}-escape-dismissed")

    probe.ipc("selectPreviewFixture", key)
    probe.wait(lambda row: phase(row, "ready", True), f"{key}-ready")
    probe.ipc("previewLock")
    probe.wait(lambda row: phase(row, "ready", True) and row["facades"]["selectedPluginVisible"], f"{key}-selected-plugin-visible")
    dismiss_preview(probe, f"{key}-ready-escape-dismissed")
    require(probe.ipc("startPreviewRetirement", key) == "true", f"{key}: retire refused")
    fallback("retiring", "retiring")
    probe.ipc("releasePreviewRetirement")
    probe.wait(lambda row: phase(row, "absent", True), f"{key}-released")
    require(probe.ipc("startPreviewLoading", key) == "true", f"{key}: begin refused")
    fallback("loading", "loading")
    require(probe.ipc("failPreviewLoading", key) == "true", f"{key}: fail refused")
    fallback("failed", "failed")
    require(probe.ipc("uninstallPreviewFixture", key) == "true", f"{key}: uninstall refused")
    fallback("absent", "uninstalled", installed=False)


def ready_core(probe):
    return probe.wait(lambda row: all(row["core"][key] for key in ("bar", "desktop", "ring"))
                      and row["core"]["progress"] == 0.6, "core-ready")


def core(probe, has_theme):
    require(has_theme, "Native runtime has no theme")
    ready_core(probe)
    for scheme, color in (("first", FIRST), ("second", SECOND)):
        probe.apply(scheme, color)
        probe.wait(lambda row: row["core"]["shared"] and row["core"]["primary"] == color, "core-" + scheme)
        path, _ = probe.capture("ring", "ring-" + scheme)
        with Image.open(path) as image:
            require((*bytes.fromhex(color[1:]), 255) in image.convert("RGBA").getdata(), "Canvas did not repaint its progress in " + color)
    return True


def cold_catalog(probe, _has_theme):
    probe.wait(lambda row: row["catalog"], "catalog-mounted")
    if probe.env["M6B_CATALOG_PLUGIN"] == "2-in-1-tools":
        probe.wait(lambda row: row["catalogConstruction"], "catalog-construction")
        require("ENTRY_CONSTRUCTION_REPOINT" not in (probe.output / "shell.log").read_text(), "Catalog API was reassigned")
    return True


def fixture_player(work, runtime, resources):
    spec = importlib.util.spec_from_file_location("theme_mpris", FIXTURES / "plugin-settings-mpris-peer.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    peers = module.Fixture(work, runtime, resources)
    # Seed identical paused tracks, so any selected peer produces stable pixels.
    for peer in peers.peers.values():
        peer.change(dict(PlaybackStatus="Paused", Position=36000000, Metadata=peer.metadata("Theme parity")))
    return peers.address


def run(source, output, work, case, session, *, action=None, **options):
    with FixtureResources() as resources:
        return run_with_resources(source, output, work, case, session, resources, action, **options)


def run_with_resources(source, output, work, case, session, resources, action, **options):
    shell, isolated = prepare(source, work, case, **options)
    if case in ("core", "pixels"):
        isolated["DBUS_SESSION_BUS_ADDRESS"] = fixture_player(work, Path(isolated["XDG_RUNTIME_DIR"]), resources)
    if case == "facades":
        shutil.copyfile(shell / "VERSION", output / "fixture-VERSION")
    env = dict(without_shell_overrides(), **session)
    env.update(isolated)
    command = ["qs", "--no-color", "-p", str(shell)]
    with (output / "shell.log").open("w") as log, sp.Popen(
        ["timeout", "--kill-after=4s", "150s", *command, "-n"], env=env, stdout=log, stderr=sp.STDOUT
    ) as process:
        probe = Probe(command, env, process, work, output)
        try:
            state = probe.wait(lambda row: row["loaded"] and row["native"] and row["native"]["visible"], "ready")
            require(probe.ipc("remember") == "true", "Native consumer not mounted")
            driver = action or {"palette": palette, "scale": scale, "island": island, "facades": facades,
                                "lock-fallback": lock_fallback,
                                "core": core, "cold-catalog": cold_catalog}[case]
            passed = driver(probe, state["runtimeTheme"])
        finally:
            if process.poll() is None:
                probe.ipc("quit")
            require(process.wait(timeout=12) == 0, "fixture did not join with exit 0")
    (output / "verdict.txt").write_text(f"THEME_JOINED\nTHEME_{'PASS' if passed else 'RED'} {case}\n")
    return 0 if passed else 1


def main():
    selector = argparse.ArgumentParser(add_help=False)
    selector.add_argument("--case", choices=CASES, required=True)
    selector.add_argument("--catalog", type=Path)
    selector.add_argument("--plugin")
    profile_argument(selector, required=False)
    args, sys.argv[1:] = selector.parse_known_args()
    if args.case == "cold-catalog" and not (args.catalog and args.plugin):
        selector.error("cold-catalog requires --catalog and --plugin")
    if args.case == "core" and args.guest_profile is None:
        selector.error("core requires --guest-profile for the private MPRIS peer")
    if args.guest_profile is not None:
        activate_profile(args.guest_profile)
        sys.argv.extend(("--guest-profile", str(args.guest_profile)))
    source, output, session = parse_guest_args(__doc__, loader_workspace=args.guest_profile is not None)
    try:
        with tempfile.TemporaryDirectory(prefix="m6b-", dir=os.environ["TMPDIR"]) as scratch:
            return run(source, output, Path(scratch), args.case, session, catalog=args.catalog, plugin=args.plugin)
    except (AssertionError, OSError, sp.SubprocessError) as exc:
        print(f"THEME_ERROR {args.case}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
