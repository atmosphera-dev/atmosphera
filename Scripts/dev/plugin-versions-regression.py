#!/usr/bin/env python3
"""Drive the real plugin menu and rendered surfaces in a private niri shell."""
import argparse
from contextlib import contextmanager, ExitStack
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import subprocess
import tempfile
import time
from xml.sax.saxutils import escape

from fixture_profile import without_shell_overrides
from qml_probe import inject_probe, probe_owner_path
from plugin_core_probe import store_diagnostic
from workspace_guard import check_execution_paths


def publish(catalog, version, stamp, *, broken=False, all_placements=False, save_on_retire=False):
    payload = catalog / "generation-probe"
    payload.mkdir(parents=True, exist_ok=True)
    manifest = dict(id=payload.name, name="Generation Probe", version=version,
                    minAtmospheraVersion="0.9.0", author="Fixture", official=False,
                    license="MIT", repository="local-fixture", description="Version fixture",
                    tags=["Fixture"], entryPoints=dict(barWidget="BarWidget.qml", panel="Panel.qml", settings="Settings.qml"),
                    metadata=dict(settingsSchema=dict(version=1, fields={"label": dict(type="String", editorUsage="configuration")}),
                                  defaultSettings=dict(label="default")), dependencies=dict(plugins=[]))
    entries = ["Settings", "BarWidget", "Panel"]
    if all_placements:
        manifest["entryPoints"].update(desktopWidget="DesktopWidget.qml", controlCenterWidget="ControlCenterWidget.qml")
        entries += ["DesktopWidget", "ControlCenterWidget"]
    if save_on_retire:
        manifest["entryPoints"]["main"] = "Main.qml"
        (payload / "Main.qml").write_text('''import QtQuick
Item {
  required property var pluginApi
  function saveFinalSettings() {
    pluginApi.pluginSettings.label = "saved-by-A-on-retirement";
    pluginApi.saveSettings();
  }
  Component.onDestruction: saveFinalSettings()
}
''')
    (payload / "manifest.json").write_text(json.dumps(manifest))
    (catalog / "registry.json").write_text(json.dumps({"plugins": [manifest]}))
    (payload / "Child.qml").write_text(f'import QtQuick\nText {{ property string stamp: "child-{stamp}" }}\n')
    (payload / "logic.js").write_text(f'.pragma library\nfunction tag() {{ return "js-{stamp}" }}\n')
    for entry in entries:
        qml = f'''import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import qs.Portals
import "logic.js" as Logic

Item {{
  id: root
  property var pluginApi: null
  property var screen: null
  property int sectionWidgetIndex: -1
  property string probeMode: "{stamp}"
  property string probeId: Math.random().toString(36)
  implicitWidth: 380
  implicitHeight: 80
  Child {{ objectName: "generation-label"; color: "white"; text: "{entry}-{stamp}|" + stamp + "|" + Logic.tag()
    + ("{entry}" === "Settings" ? "|" + (root.pluginApi?.initialSettings?.label || "") : "") }}
'''
        if entry == "Settings":
            qml += '''  property string probeSave: ""
  property bool settingsDirty: probeSave !== ""
  function saveSettings() { if (probeSave) { pluginApi.field("label").set(probeSave); pluginApi.saveSettings(); probeSave = ""; } }
  function openChooser(which) { if (which === "legacy") legacy.open(); else portal.open(); }
  function cancelPortal() { portal.close(); }
  FileDialog { id: legacy; title: "GEN Legacy Chooser" }
  PortalFilePicker { id: portal; title: "GEN Portal Chooser" }
'''
        if entry == "BarWidget" and broken:
            qml += "  NonexistentProbeType {}\n"
        (payload / (entry + ".qml")).write_text(qml + "}\n")
    return manifest


def check_store(workspace, source):
    root, catalog = workspace / "installs", workspace / "catalog"
    key = "generation-probe"
    folder = root / key
    command = ["python3", "-B", str(source / "Scripts/python/plugin-install-store.py")]
    errors = []
    snapshot = json.dumps({"kind": "local", "path": str(catalog)})

    def run(action, *args):
        return subprocess.run([*command, action, str(root), *args], capture_output=True, text=True, timeout=10)

    def check(name, predicate, result):
        ok = result.returncode == 0 and predicate(json.loads(result.stdout)["value"])
        print("PASS" if ok else "FAIL", name, result.stderr.strip() if ok else store_diagnostic(result), flush=True)
        if not ok:
            errors.append(name)

    publish(catalog, "1.0.0", "A")
    run("seed", key, catalog.as_uri()).check_returncode()
    invalid = root / "invalid-receipt"
    invalid.mkdir()
    (invalid / ".versions.json").write_text("[]")
    check("malformed receipt does not hide other installs", lambda rows: set(rows) == {key}, run("scan", str(catalog)))

    publish(catalog, "2.0.0", "B")
    (catalog / key / "manifest.json").write_text("{}")
    check("failed bundled refresh still reports selected payload",
          lambda rows: rows.get(key, {}).get("manifest", {}).get("version") == "1.0.0",
          run("bootstrap", str(catalog), key))

    publish(catalog, "2.0.0", "B")
    run("stage", key, snapshot).check_returncode()
    folder.chmod(0o300)  # Rename works; listing for post-commit pruning does not.
    try:
        result = run("activate", key, "2.0.0", "")
        selected = json.loads((folder / ".versions.json").read_text())
        check("committed receipt survives denied directory enumeration",
              lambda row: row["manifest"]["version"] == selected["active"] == "2.0.0" and row["previous"] == "1.0.0", result)
    finally:
        folder.chmod(0o700)

    # An operation must inspect the manifest of the directory it will actually
    # select; a same-number source commit cannot rewrite a retained version.
    publish(catalog, "1.0.0", "candidate")
    retained = folder / "1.0.0" / "manifest.json"
    retained_data = json.loads(retained.read_text())
    retained_data["minNoctaliaVersion"] = "99.0.0"
    retained.write_text(json.dumps(retained_data))
    check("stage reports the actual retained version's compatibility floor",
          lambda row: row.get("minNoctaliaVersion") == "99.0.0", run("stage", key, snapshot))
    check("stage leaves protected previous version in place without a snapshot",
          lambda row: row["version"] == "1.0.0" and not list(folder.glob(".stage*")),
          run("stage", key, snapshot))

    # A capture beyond the active/previous pair can be collected while the
    # runtime is retiring. Activation must still use the exact staged bytes.
    publish(catalog, "3.0.0", "captured")
    run("stage", key, snapshot).check_returncode()
    active = json.loads((folder / ".versions.json").read_text())["active"]
    run("activate", key, "3.0.0", "", "retained", str(os.getpid()), active, "3.0.0").check_returncode()
    for version in ("4.0.0", "5.0.0"):
        publish(catalog, version, version)
        run("stage", key, snapshot).check_returncode()
        run("activate", key, version, "").check_returncode()
    publish(catalog, "3.0.0", "different")
    run("stage", key, snapshot).check_returncode()
    run("capture-ack", key, "retained").check_returncode()
    pruned = not (folder / "3.0.0").exists()
    check("activation restores the staged immutable bytes after capture pruning",
          lambda row: pruned and row["manifest"]["version"] == "3.0.0"
          and '"child-captured"' in (folder / "3.0.0" / "Child.qml").read_text()
          and not list(folder.glob(".stage*")), run("activate", key, "3.0.0", ""))

    receipt = (folder / ".versions.json").read_bytes()
    cases = (("panel", "missing.qml"), ("settings", "as-directory"),
             ("wallpapers", "."), ("wallpapers", "manifest.json"),
             ("wallpapers", "Directory.qml"), ("wallpapers", "Missing.qml"), ("icons", "as-directory"),
             ("desktopWidgetSettings", False))
    for entry, value in cases:
        manifest = publish(catalog, "6.0.0", "invalid")
        (catalog / key / "as-directory").mkdir(exist_ok=True)
        (catalog / key / "Directory.qml").mkdir(exist_ok=True)
        manifest["entryPoints"][entry] = value
        (catalog / key / "manifest.json").write_text(json.dumps(manifest))
        result = run("stage", key, snapshot)
        outcome = json.loads(result.stdout)
        ok = (result.returncode != 0 and not outcome["ok"] and outcome["code"] == "payload-invalid"
              and entry in outcome["detail"] and (folder / ".versions.json").read_bytes() == receipt)
        print("PASS" if ok else "FAIL", "reject invalid declared", entry, outcome["detail"], flush=True)
        if not ok:
            errors.append("reject invalid declared " + entry)

    literal_catalog = workspace / "source with 'quote' and %"
    literal_manifest = publish(literal_catalog, "7.0.0", "literal")
    literal_manifest["entryPoints"]["wallpapers"] = "Panel.qml"
    literal_manifest["entryPoints"]["futureEntry"] = {"format": "unknown"}
    (literal_catalog / key / "as-directory").mkdir()
    (literal_catalog / key / "manifest.json").write_text(json.dumps(literal_manifest))
    local_url = "file://" + str(literal_catalog)
    local_snapshot = json.dumps({"kind": "local", "path": str(literal_catalog)})
    check("resolve keeps an unescaped literal path", lambda row: row == json.loads(local_snapshot), run("resolve", local_url))
    check("valid wallpaper view and unknown entry preserved on a literal path",
          lambda row: row["entryPoints"] == literal_manifest["entryPoints"], run("stage", key, local_snapshot))
    check("catalog and payload share literal local path handling",
          lambda row: row["plugins"][0]["version"] == "7.0.0", run("catalog", local_snapshot))
    for args in (("resolve", ""), ("resolve", "file://"),
                 ("catalog", ""), ("stage", key, ""),
                 ("catalog", '{"kind":"local","path":""}'), ("stage", key, '{"kind":"local","path":""}')):
        result = run(*args)
        outcome = json.loads(result.stdout)
        diagnostic = "Missing or invalid plugin source URL" if args == ("resolve", "") else (
            "Invalid literal local plugin source directory" if "file://" in args or args[-1].startswith("{")
            else "Invalid source descriptor JSON")
        ok = (result.returncode != 0 and not outcome["ok"] and outcome["code"] == "source-rejected"
              and outcome["detail"] == diagnostic)
        print("PASS" if ok else "FAIL", args[0], "rejects empty acquisition input", flush=True)
        if not ok:
            errors.append(args[0] + " empty acquisition input")

    return errors


class Probe:
    def __init__(self, workspace, source):
        self.work = workspace
        self.source = source
        self.catalog = workspace / "catalog"
        self.shell = workspace / "shell"
        self.config = workspace / "config"
        self.errors = []
        shutil.copytree(source, self.shell, ignore=shutil.ignore_patterns(".git", ".direnv", ".envrc", "__pycache__"))
        owner = probe_owner_path(self.shell)
        shutil.copyfile(source / "Scripts/dev/fixtures/plugin-versions.qml", self.shell / "VersionProbe.qml")
        owner.write_text(inject_probe(owner.read_text(), "  VersionProbe {}"))
        runtime = Path(os.environ["XDG_RUNTIME_DIR"])
        socket = next(runtime.glob("niri.wayland-*.sock"))
        self.env = dict(without_shell_overrides(), GEN_CATALOG=str(self.catalog), GEN_HOST_WIDGET="1", QT_QPA_PLATFORM="wayland",
                        WAYLAND_DISPLAY=re.match(r"niri\.(wayland-\d+)\.", socket.name)[1], NIRI_SOCKET=str(socket),
                        XDG_CONFIG_HOME=str(self.config), XDG_STATE_HOME=str(workspace / "state"),
                        XDG_CACHE_HOME=str(workspace / "cache"), XDG_DATA_HOME=str(workspace / "data"))
        self.key = hashlib.sha256(f"file://{self.catalog}".encode()).hexdigest()[:6] + ":generation-probe"
        self.install = self.config / "atmosphera/plugins" / self.key

    def ipc(self, *args):
        return subprocess.check_output(["qs", "ipc", "-p", str(self.shell / "shell.qml"), "call", "generation", *args],
                                       env=self.env, text=True, stderr=subprocess.DEVNULL, timeout=4).strip()

    def action(self, name):
        response = self.ipc("action", name)
        print("action", name, response, flush=True)
        return response

    def wait(self, name, predicate, *, seconds=10, required=False):
        until = time.monotonic() + seconds
        state = None
        while self.proc.poll() is None and time.monotonic() < until:
            try:
                state = json.loads(self.ipc("snapshot"))
                if predicate(state):
                    print("PASS", name, json.dumps(state), flush=True)
                    return state
            except (subprocess.SubprocessError, json.JSONDecodeError):
                pass
            time.sleep(0.15)
        self.check(name, False, state)
        if required:
            raise RuntimeError(name)
        return state or {}

    def check(self, name, ok, evidence=None):
        print("PASS" if ok else "FAIL", name, json.dumps(evidence), flush=True)
        if not ok:
            self.errors.append(name)
        return ok

    @contextmanager
    def running(self, name, shell_env=None):
        with ExitStack() as cleanup:
            runtime = Path(cleanup.enter_context(tempfile.TemporaryDirectory(prefix="pv-", dir=os.environ["TMPDIR"])))
            bus_conf = runtime / "session.conf"
            bus_conf.write_text(f"""<busconfig>
  <type>session</type><auth>EXTERNAL</auth>
  <listen>unix:path={escape(str(runtime / 'bus'))}</listen>
  <policy context="default"><allow own="*"/><allow send_destination="*"/><allow receive_sender="*"/></policy>
</busconfig>""")

            def launch(argv, log_name, stdout=None, extra_env=None):
                log = cleanup.enter_context((self.work / log_name).open("w"))
                proc = subprocess.Popen(argv, env=dict(self.env, **(extra_env or {})), stdout=log if stdout is None else stdout, stderr=log, text=True)

                def stop():
                    if proc.poll() is None:
                        proc.terminate()
                        try:
                            proc.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                            proc.wait(timeout=5)
                    if proc.stdout:
                        proc.stdout.close()

                cleanup.callback(stop)
                return proc

            daemon = launch(["dbus-daemon", "--nofork", f"--config-file={bus_conf}", "--print-address=1"],
                            name + "-bus.log", subprocess.PIPE)
            with selectors.DefaultSelector() as selector:
                selector.register(daemon.stdout, selectors.EVENT_READ)
                if not selector.select(8):
                    raise RuntimeError("private D-Bus did not publish its address")
                address = daemon.stdout.readline().strip()
            if not address.startswith(f"unix:path={runtime / 'bus'},guid="):
                raise RuntimeError("private D-Bus did not publish the owned socket")
            self.env.update(DBUS_SESSION_BUS_ADDRESS=address, XDG_DESKTOP_PORTAL_DIR=str(self.shell / "Portals"),
                            WAYLAND_DISPLAY=str(Path(self.env["XDG_RUNTIME_DIR"]) / self.env["WAYLAND_DISPLAY"]),
                            XDG_RUNTIME_DIR=str(runtime), XDG_CURRENT_DESKTOP="niri")
            config = self.config / "xdg-desktop-portal"
            config.mkdir(parents=True, exist_ok=True)
            (config / "niri-portals.conf").write_text("[preferred]\ndefault=atmosphera\n")
            self.proc = launch(["qs", "-n", "-p", str(self.shell / "shell.qml"), "--no-color"], name + ".log", extra_env=shell_env)
            self.wait("private shell ready", lambda s: s["ready"] and not s["fetching"], seconds=35, required=True)
            if name == "lifecycle":
                launch(["/usr/lib/xdg-desktop-portal", "--replace", "--verbose"], name + "-portal.log")
                for _ in range(25):
                    status = subprocess.run(["busctl", "--address=" + address, "status", "org.freedesktop.portal.Desktop"],
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2)
                    if status.returncode == 0:
                        break
                    time.sleep(0.2)
                else:
                    raise RuntimeError("private portal frontend did not acquire its name")
            try:
                yield
            finally:
                if self.proc.poll() is None:
                    self.action("quit")
                    self.proc.wait(timeout=10)

    def versions(self, *expected):
        actual = sorted(path.name for path in self.install.iterdir() if (path / "manifest.json").is_file())
        self.check("version directories " + ", ".join(expected), actual == sorted(expected), actual)

    def render(self, stamp, *, setting=None, close=True):
        match = lambda part: f"{part}-{stamp}|child-{stamp}|js-{stamp}"
        self.wait("runtime settled " + stamp, lambda s: not s["switching"], required=True)
        self.wait("widget " + stamp, lambda s: s["widget"] and s["widget"]["label"] == match("BarWidget"), seconds=2)
        self.action("panel")
        self.wait("panel " + stamp, lambda s: s["panel"] and s["panel"]["label"] == match("Panel"), seconds=2)
        # The panel and the settings popup both request compositor focus.
        # Exercise them in sequence so an in-flight panel open cannot dismiss
        # the next presentation before its editor is ready.
        self.action("panel-close")
        self.wait("panel closed before settings opens", lambda s: not s["panel"], seconds=4, required=True)
        self.action("instance" if setting else "global")
        self.wait("settings " + stamp, lambda s: s["page"] and s["page"]["label"].startswith(match("Settings"))
                  and (setting is None or s["page"]["label"].endswith("|" + setting)), seconds=2)
        if close:
            self.close()

    def close(self):
        self.wait("settings idle", lambda s: not s["busy"], seconds=10, required=True)
        response = self.action("close")
        if response.startswith("{") and json.loads(response).get("dirty"):
            self.action("close-fixture")
        self.wait("settings closed", lambda s: not s["page"], seconds=3, required=True)

    def run(self):
        publish(self.catalog, "1.0.0", "A")
        with self.running("lifecycle"):
            self.action("source")
            self.action("local-only")
            self.action("refresh")
            self.wait("fixture catalog", lambda s: s["catalog"] == "1.0.0" and not s["fetching"], required=True)
            self.action("install")
            self.wait("installed A", lambda s: s["version"] == "1.0.0", required=True)
            schema_cache = Path(self.env["XDG_CACHE_HOME"]) / "atmosphera" / "plugin-schemas"
            schema_cache.mkdir(parents=True, exist_ok=True)
            mode = schema_cache.stat().st_mode & 0o777
            schema_cache.chmod(0o500)
            try:
                self.action("enable")
                self.wait("settings owner failure keeps the selected version and enabled flag",
                          lambda s: s["enabled"] and s["version"] == "1.0.0" and not s["loaded"] and s["loadError"],
                          required=True)
            finally:
                schema_cache.chmod(mode)
            self.action("reload")
            self.wait("same-version reload recovers a missing runtime after settings repair",
                      lambda s: (s["last"] or [None])[0] == "reload" and s["last"][1]["status"] == "completed"
                      and s["loaded"] and s["version"] == "1.0.0" and not s["loadError"], required=True)
            self.action("place")
            self.wait("widget placed", lambda s: bool(s["widget"]), required=True)
            self.versions("1.0.0")
            self.render("A")
            original_widget = json.loads(self.ipc("snapshot"))["widget"]["id"]
            publish(self.catalog, "1.0.0", "same-version-edit")
            self.action("reload")
            self.wait("same-version local reload reports unchanged and retains the runtime",
                      lambda s: s["last"][0] == "reload" and s["last"][1]["status"] == "unchanged"
                      and s["widget"] and s["widget"]["id"] == original_widget, seconds=5)
            self.wait("unchanged reload notice names the selected version",
                      lambda s: "1.0.0" in s["lastNotice"], seconds=2)
            manifest = publish(self.catalog, "1.1.0", "missing-panel")
            (self.catalog / manifest["id"] / "Panel.qml").unlink()
            self.action("reload")
            self.wait("missing entry rejected before replacing the running version",
                      lambda s: s["last"][0] == "reload" and s["last"][1]["status"] == "failed"
                      and s["last"][1]["presentation"]["messageKey"] == "panels.plugins.store-payload-invalid"
                      and s["version"] == "1.0.0"
                      and s["widget"] and s["widget"]["id"] == original_widget, seconds=5)
            matching = [line for line in (self.work / "lifecycle.log").read_text().splitlines()
                        if "operation=reload" in line and "code=payload-invalid" in line
                        and "panel is not a file inside its version: Panel.qml" in line]
            self.check("missing panel detail appears in the reporter log once", len(matching) == 1, matching)
            self.action("instance")
            self.wait("instance editor open", lambda s: bool(s["page"] and s["page"]["label"]), required=True)
            self.action("save")
            self.wait("settings saved", lambda s: any(w.get("instanceSettings", {}).get("label") == "kept-instance" for w in s["placements"]), seconds=4)
            self.close()
            self.action("global")
            self.wait("chooser owner open", lambda s: bool(s["page"] and s["page"]["label"]), required=True)
            self.action("portal")
            self.wait("chooser rendered", lambda s: s["picker"] == s["backend"] == 1, required=True)
            self.action("uninstall")
            retired = self.wait("uninstall closes chooser and settings", lambda s: not (s["version"] or s["page"] or s["picker"] or s["backend"]), seconds=4)
            if retired.get("page"):
                self.close()  # Allow the same assertions to continue on the baseline.
                self.wait("baseline uninstall after manual close", lambda s: not s["version"], required=True)
            publish(self.catalog, "2.0.0", "B")
            self.action("refresh")
            self.wait("catalog B", lambda s: s["catalog"] == "2.0.0" and not s["fetching"], required=True)
            self.action("install")
            b = self.wait("reinstalled B", lambda s: s["version"] == "2.0.0", required=True)
            self.check("flags, placement and key survive reinstall", b["enabled"] and b["placements"] and b["key"] == self.key, b)
            if not b["loaded"] and not b["enabled"]:
                self.action("enable")
            self.wait("reinstall enabled", lambda s: s["loaded"], required=True)
            if not b["placements"]:
                self.action("place")
            self.versions("2.0.0")
            self.render("B", setting="kept-instance")
            self.action("check")
            self.wait("manual no-update result", lambda s: s["checkResult"] and not s["update"], seconds=3)
            publish(self.catalog, "3.0.0", "C")
            self.action("check")
            c = self.wait("manual check refreshes published update", lambda s: s["catalog"] == "3.0.0" and bool(s["checkResult"] and s["update"]), seconds=4)
            if not c.get("update"):
                self.action("refresh")
                self.wait("baseline refresh sees update", lambda s: s["catalog"] == "3.0.0" and bool(s["update"]), required=True)
            self.action("update")
            self.wait("updated C", lambda s: s["version"] == "3.0.0" and s["loaded"], required=True)
            self.versions("2.0.0", "3.0.0")
            self.render("C", setting="kept-instance")
            publish(self.catalog, "4.0.0", "D")
            if (self.install / "manifest.json").is_file():
                # Exercise the legacy reload route as well; it did not read the source.
                shutil.copytree(self.catalog / "generation-probe", self.install, dirs_exist_ok=True)
            self.action("reload")
            self.wait("reload selects bumped version", lambda s: s["version"] == "4.0.0" and s["loaded"], seconds=4)
            self.versions("3.0.0", "4.0.0")
            self.render("D", setting="kept-instance")
            if self.check("visible rollback button invoked", self.action("rollback") == "ok"):
                self.wait("rolled back C", lambda s: s["version"] == "3.0.0" and s["loaded"], required=True)
                self.render("C", setting="kept-instance")
            publish(self.catalog, "5.0.0", "E", broken=True)
            self.action("refresh")
            self.wait("bad version listed", lambda s: s["catalog"] == "5.0.0" and bool(s["update"]), required=True)
            self.action("update")
            self.wait("failed version shown with rollback", lambda s: s["version"] == "5.0.0" and s["loadError"] and s["rollback"], seconds=4)
            time.sleep(0.8)
            self.wait("no automatic rollback", lambda s: s["version"] == "5.0.0" and not s["loaded"]
                      and not (s["widget"] or {}).get("label"), seconds=2)
            if self.check("explicit recovery action", self.action("rollback") == "ok"):
                self.wait("recovered C", lambda s: s["version"] == "3.0.0" and s["loaded"] and not s["loadError"], required=True)
                self.render("C", setting="kept-instance")
            self.action("remote-reload")
            self.wait("remote reload uses the selected payload without contacting its source",
                      lambda s: s["last"][0] == "remote-reload" and s["last"][1]["status"] == "completed"
                      and s["version"] == "3.0.0" and s["widget"] and s["widget"]["label"] == "BarWidget-C|child-C|js-C", seconds=5)
            previous = self.install / "5.0.0"
            unavailable = self.install / ".unavailable"
            previous.rename(unavailable)
            try:
                self.check("attempt rollback to missing previous payload", self.action("rollback") == "ok")
                self.wait("rejected rollback keeps the still-selected runtime rendered",
                          lambda s: s["version"] == "3.0.0" and s["loaded"] and s["loadError"] and not s["switching"]
                          and s["widget"] and s["widget"]["label"] == "BarWidget-C|child-C|js-C", seconds=5)
            finally:
                unavailable.rename(previous)
            # The UI prefers an available update over incidental catalog errors.
            # Clear the newer listing before checking the no-update error routes.
            publish(self.catalog, "3.0.0", "C")
            self.action("refresh")
            self.wait("catalog returns to selected version",
                      lambda s: s["catalog"] == "3.0.0" and not s["fetching"], required=True)
            self.action("invalid-source")
            self.wait("automatic source-add refresh settles before opening the manual check",
                      lambda s: not s["fetching"], required=True)
            self.check("manual check starts after source add", self.action("check") == "ok")
            self.wait("missing source URL settles with a visible result",
                      lambda s: "Missing URL" in (s["checkResult"] or "") and not s["fetching"], seconds=4)
            self.action("remove-invalid-source")
            (self.catalog / "registry.json").unlink()
            self.wait("automatic source-remove refresh settles before the manual check",
                      lambda s: not s["fetching"], required=True)
            self.check("manual check starts after source removal", self.action("check") == "ok")
            self.wait("manual fetch error shown", lambda s: s["checkResult"] and re.search("fail|error|unable|could not", s["checkResult"], re.I), seconds=4)

    def seed_disable_placements(self):
        config = self.config / "atmosphera"
        settings = config / "settings"
        settings.mkdir(parents=True)
        (config / "settings.json").write_text(json.dumps(dict(settingsVersion=62)))
        output = json.loads(subprocess.check_output(["niri", "msg", "--json", "outputs"], env=self.env, timeout=5))
        screen = sorted(output)[0]

        def row(label):
            return dict(id="plugin:" + self.key, instanceSettings=dict(label=label))

        documents = {
            "bar": dict(widgets=dict(left=[dict(id="Spacer"), row("bar")], center=[], right=[])),
            "desktopWidgets": dict(enabled=True, monitorWidgets=[dict(name=screen, widgets=[row("desktop")])]),
            "controlCenter": dict(shortcuts=dict(left=[row("control-center")], right=[])),
        }
        for name, data in documents.items():
            (settings / (name + ".json")).write_text(json.dumps(data))

    def disable_placements(self):
        self.seed_disable_placements()
        self.env.update(GEN_DISABLE_PLACEMENTS="1", GEN_HOST_WIDGET="0")
        publish(self.catalog, "1.0.0", "A", all_placements=True)
        expected = {"bar": "bar", "desktop": "desktop", "controlCenter": "control-center"}

        def mounted(state, labels):
            return {view["address"]["kind"]: view["label"] for view in state["placementViews"]} == labels

        with self.running("disable-placements"):
            self.action("source")
            self.action("local-only")
            self.action("refresh")
            self.wait("fixture catalog", lambda s: s["catalog"] == "1.0.0" and not s["fetching"], required=True)
            self.action("install")
            self.wait("installed A", lambda s: s["version"] == "1.0.0", required=True)
            self.action("enable-retained")
            before = self.wait("enabled with all three rendered placements", lambda s: mounted(s, expected), required=True)
            self.check("all original placement addresses observed", len(before["placementViews"]) == 3)
            self.action("disable")
            disabled = self.wait("disabled runtime retires and the three views disappear",
                                 lambda s: not (s["enabled"] or s["loaded"] or s["retiring"] or s["placementViews"]),
                                 required=True)
            self.check("disabled bar has no rendered placeholder", disabled["barInstances"] == 0, disabled)
            self.check("disable keeps settings and layout rows", disabled["placementRows"] == before["placementRows"], disabled)
            self.action("enable-retained")
            after = self.wait("re-enabled with all three rendered placements", lambda s: mounted(s, expected))
            self.check("re-enable leaves original rows unchanged", after.get("placementRows") == before["placementRows"], after)
            self.check("re-enable restores the original addresses and settings",
                       sorted(json.dumps(v, sort_keys=True) for v in after.get("placementViews", []))
                       == sorted(json.dumps(v, sort_keys=True) for v in before["placementViews"]), after)

    def cold_reinstall_bar(self):
        self.env["GEN_HOST_WIDGET"] = "0"  # Exercise the natural bar, not the fixture loader.
        manifest = publish(self.catalog, "1.0.0", "A")
        bar_source = self.catalog / manifest["id"] / "BarWidget.qml"
        text = bar_source.read_text()
        bar_source.write_text(text.replace(
            ' + Logic.tag()',
            ' + Logic.tag() + "|" + (root.pluginApi?.settingsView.label ?? "") + "|" + root.sectionWidgetIndex',
        ))
        config = self.config / "atmosphera"
        settings = config / "settings"
        settings.mkdir(parents=True)
        widget_id = "plugin:" + self.key
        retained = dict(id=widget_id, instanceSettings=dict(label="kept-cold-reinstall"))
        bar_path = settings / "bar.json"
        bar_path.write_text(json.dumps(dict(widgets=dict(left=[], center=[], right=[dict(id="Spacer"), retained]))))
        (config / "settings.json").write_text(json.dumps(dict(settingsVersion=67)))
        (config / "plugins.json").write_text(json.dumps(dict(version=6,
            sources=[dict(name="Fixture", url=self.catalog.as_uri(), enabled=True)],
            states={self.key: dict(enabled=True, sourceUrl=self.catalog.as_uri())})))
        store = ["python3", "-B", str(self.source / "Scripts/python/plugin-install-store.py")]
        root = config / "plugins"
        snapshot = json.dumps(dict(kind="local", path=str(self.catalog)))
        subprocess.run([*store, "stage", str(root), self.key, snapshot], check=True, timeout=10)
        subprocess.run([*store, "activate", str(root), self.key, "1.0.0", ""], check=True, timeout=10)
        initial_environment = self.env.copy()

        def visible_bar(state):
            widget = state["widget"]
            return (widget and widget["visible"]
                    and widget["label"] == "BarWidget-A|child-A|js-A|kept-cold-reinstall|1")

        with self.running("before-uninstall"):
            self.wait("installed plugin renders its saved bar widget", visible_bar, required=True)
            self.action("uninstall")
            self.wait("runtime and install removed", lambda s: not (s["loaded"] or s["version"]), required=True)
        self.env = initial_environment
        with self.running("after-restart"):
            self.wait("absent widget not projected on restart", lambda s: not s["placements"], required=True)
            saved = json.loads(bar_path.read_text())["widgets"]["right"][1]
            self.check("absent widget remains on disk at the old address", saved == retained, saved)
            self.action("refresh")
            self.wait("fixture catalog", lambda s: s["catalog"] == "1.0.0" and not s["fetching"], required=True)
            self.action("install")
            self.wait("reinstall restores runtime and effective Settings row",
                      lambda s: s["loaded"] and len(s["placements"]) == 1
                      and s["placements"][0]["instanceSettings"] == retained["instanceSettings"], required=True)
            self.wait("natural bar remounts widget at the saved index with its instance setting", visible_bar, required=True)

    def migrate(self):
        manifest = publish(self.catalog, "1.0.0", "A")
        config = self.config / "atmosphera"
        config.mkdir(parents=True)
        shutil.copytree(self.catalog / manifest["id"], self.install)
        (config / "plugins.json").write_text(json.dumps(dict(version=6, sources=[], states={self.key: {"enabled": True}})))
        with self.running("migration"):
            self.wait("flat manifest loads", lambda s: s["version"] == "1.0.0" and s["loaded"] and s["enabled"], required=True)
            self.versions("1.0.0")
            self.check("flat entry removed", not (self.install / "Child.qml").exists())

    def update_held_save(self, native_io):
        config = self.config / "atmosphera"
        preferences = config / "settings/plugins" / (self.key + ".json")
        marker, gate, schedule = (self.work / name for name in ("held.json", "release", "schedule.json"))
        armed = self.work / "hold-final-save"
        os.mkfifo(gate, 0o600)
        schedule.write_text(json.dumps({"rules": [{"phase": "rename", "file": str(preferences),
                                                  "marker": str(marker), "gate": str(gate), "enabled": str(armed)}]}))
        publish(self.catalog, "1.0.0", "A", save_on_retire=True)
        with self.running("update-held", {"LD_PRELOAD": str(native_io), "ATCQ_NATIVE_SCHEDULE": str(schedule)}):
            self.action("source")
            self.action("local-only")
            self.action("refresh")
            self.wait("fixture catalog", lambda s: s["catalog"] == "1.0.0" and not s["fetching"], required=True)
            self.action("install")
            self.wait("installed A", lambda s: s["version"] == "1.0.0", required=True)
            self.action("enable")
            a = self.wait("A ready", lambda s: s["phase"] == "ready", required=True)
            publish(self.catalog, "2.0.0", "B")
            self.action("refresh")
            self.wait("B offered", lambda s: s["update"] and s["update"]["availableVersion"] == "2.0.0" and not s["fetching"], required=True)
            armed.touch()
            try:
                self.action("update")
                self.wait("A final settings publication held during retirement", lambda s: marker.is_file()
                          and s["phase"] == "retiring" and s["generation"] == a["generation"]
                          and s["switching"] and not s["loaded"] and s["version"] == "1.0.0", required=True)
                evidence = json.loads(marker.read_text())
                assert evidence["pid"] == self.proc.pid and evidence["phase"] == "rename"
                assert evidence["file"] == str(preferences)
                assert not preferences.exists() or json.loads(preferences.read_text()).get("label") != "saved-by-A-on-retirement"
            finally:
                if marker.is_file():
                    fd = os.open(gate, os.O_WRONLY | os.O_NONBLOCK)
                    try:
                        os.write(fd, b"0\n")
                    finally:
                        os.close(fd)
            self.wait("B ready without user action", lambda s: s["phase"] == "ready"
                      and s["generation"] > a["generation"] and s["loaded"] and not s["switching"]
                      and s["version"] == "2.0.0" and (s["last"] or [])[:2] == ["update", True]
                      and s["runtimeLabel"] == "saved-by-A-on-retirement", required=True)
            assert json.loads(preferences.read_text())["label"] == "saved-by-A-on-retirement"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--case", choices=("store", "bar-cold-reinstall", "disable-placements", "update-held-save", "full"), default="full")
    parser.add_argument("--native-io", type=Path, help="matching ConfigQml native IO control library for update-held-save")
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    source = Path(__file__).resolve().parents[2]
    check_execution_paths(parser, workspace, source=source)
    if args.case == "update-held-save" and (not args.native_io or not args.native_io.is_file()):
        parser.error("update-held-save requires --native-io")
    workspace.mkdir(parents=True)
    if args.case == "update-held-save":
        proof = Probe(workspace / "held-save", source)
        proof.update_held_save(args.native_io.resolve())
        return bool(proof.errors)
    if args.case == "bar-cold-reinstall":
        bar = Probe(workspace / "bar-cold-reinstall", source)
        bar.cold_reinstall_bar()
        return bool(bar.errors)
    if args.case == "disable-placements":
        disable = Probe(workspace / "disable", source)
        disable.disable_placements()
        return bool(disable.errors)
    errors = check_store(workspace / "store", source)
    if args.case == "store":
        return bool(errors)
    lifecycle = Probe(workspace / "live", source)
    lifecycle.run()
    migration = Probe(workspace / "flat", source)
    migration.migrate()
    errors += lifecycle.errors + migration.errors
    print("Failures:", len(errors), ", ".join(errors), flush=True)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
