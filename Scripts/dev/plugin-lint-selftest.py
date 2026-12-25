#!/usr/bin/env python3
"""Regression cases for actual upgrade failures; execute only in VM/CI."""
import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

parser = argparse.ArgumentParser()
args, remaining = parser.parse_known_args()
CHECKER = Path(__file__).with_name("plugin-lint.py")
spec = importlib.util.spec_from_file_location("plugin_lint", CHECKER)
lint = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lint)
# What the shell needs before it loads a plugin at all.
NO_SETTINGS = {"settingsSchema": {"version": 1, "fields": {}}}


class Regression(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.plugin = self.root / "example"
        self.plugin.mkdir()
        self.manifest = {"id": "example", "version": "1.0.1",
                         "minAtmospheraVersion": "0.8.0", "entryPoints": {"barWidget": "Bar.qml"},
                         "metadata": NO_SETTINGS}
        self.write("import QtQuick\nimport qs.Commons\nimport qs.Widgets\nAtmoIconButton { colorFg: pluginApi.theme.mPrimary }\n")

    def write(self, source):
        (self.plugin / "manifest.json").write_text(json.dumps(self.manifest))
        (self.plugin / "Bar.qml").write_text(source)

    def errors(self, changes=None):
        return lint.lint(self.root, changes=changes)

    def test_current_api_passes(self):
        self.assertEqual(self.errors(), [])

    def test_discovery_ownership_applies_to_plugin_helpers(self):
        helper = self.plugin / "discovery.mjs"
        helper.write_text("export const scanning = adapter => adapter.discovering;\n")
        self.assertEqual(self.errors(), [])
        helper.write_text("export const scan = adapter => { adapter.discovering = true; };\n")
        self.assertEqual(len(self.errors()), 1, self.errors())
        self.assertIn("discovery.mjs:1: discovering write: use the shared lease owner", self.errors()[0])

    def test_field_spin_submits_only_through_request_value(self):
        for handler in ("", "onValueModified: value => root.field.set(value)",
                        "onValueChanged: root.field.set(value)", "requestValue: null"):
            with self.subTest(handler=handler):
                self.write(f"""import QtQuick
import qs.Widgets as W
Item {{
    id: root
    property var field: pluginApi?.field("count")
    property int shown: root.field?.value ?? 1
    W.NSpinBox {{ value: root.shown; {handler} }}
    W.NSpinBox {{ value: root.shown; requestValue: value => root.field.set(value) }}
    W.NSpinBox {{ value: 1; onValueModified: value => console.log(value) }}
}}
""")
                self.assertEqual(len(self.errors()), 1, self.errors())
                self.assertIn(":7: field-bound spin must use NSpinBox.requestValue", self.errors()[0])

    def test_compatibility_uses_target_shell_lexer(self):
        scripts = self.root / "target" / "Scripts"
        (scripts / "dev").mkdir(parents=True)
        (scripts / "python").mkdir()
        for directory, name in (("dev", "qml-identifiers.py"), ("python", "qml_lexer.py")):
            original = lint.SHELL_ROOT / "Scripts" / directory / name
            source = original.read_text()
            if directory == "python":
                source += '\n\ndef lex(src):\n    return [], [("target", 0, len(src))]\n'
            (scripts / directory / name).write_text(source)
        self.assertEqual(lint.load_lexer(scripts.parent).lex("Style"), ([], [("target", 0, 5)]))
        self.assertEqual([token.text for token in lint.load_lexer(lint.SHELL_ROOT).lex("Style")[0]], ["Style"])

    def test_field_wrapper_checks_nested_spin_without_following_value_alias(self):
        self.write("""import QtQuick
import qs.Widgets
NPluginSettingsField {
    field: parentField
    Row {
        NSpinBox { value: projected; onValueModified: value => submit(value) }
    }
}
""")
        self.assertEqual(len(self.errors()), 1, self.errors())
        self.assertIn(":6: field-bound spin must use NSpinBox.requestValue", self.errors()[0])

    def test_digest_and_lockscreen_retired_widgets(self):
        for name in ("NIconButton", "NIcon"):
            self.write(f"import QtQuick\nimport qs.Widgets\n{name} {{}}\n")
            self.assertTrue(any("retired widget" in e for e in self.errors()))

    def test_screenshot_missing_import(self):
        self.write("import QtQuick\nimport qs.Services.Noctalia\nItem {}\n")
        self.assertTrue(any("missing shell module" in e for e in self.errors()))

    def test_color_and_unknown_member(self):
        self.write("import QtQuick\nimport qs.Commons\nItem { property color p: Color.mPrimary; property color q: AtmoColor.mTypo }\n")
        self.assertTrue(any("bare Color" in e for e in self.errors()))
        self.assertTrue(any("AtmoColor.mTypo" in e for e in self.errors()))

    def test_nested_member_is_not_public(self):
        self.write("import QtQuick\nimport qs.Commons\nItem { property var p: AtmoColor.defaultColors }\n")
        self.assertTrue(any("not a root API member" in e for e in self.errors()))

    def test_comments_strings_regex_and_template_interpolation(self):
        self.write('import QtQuick\nimport qs.Commons\nItem {\n// Color.mPrimary NIconButton\nproperty string x: "Color.mPrimary NIconButton"\nproperty var r: /Color.mPrimary/\nproperty string t: `Color.mPrimary ${pluginApi.theme.mPrimary}`\n}\n')
        self.assertEqual(self.errors(), [])
        self.write('import QtQuick\nimport qs.Commons\nItem { property string t: `${AtmoColor.mPrimary}` }\n')
        self.assertTrue(any("retired plugin route qs.Commons.AtmoColor" in e for e in self.errors()))
        self.write('import QtQuick\nimport qs.Commons\nItem { property string t: `${Color.mPrimary}` }\n')
        self.assertTrue(any("bare Color" in e for e in self.errors()))

    def test_version_bump_is_required_for_changed_plugin(self):
        self.assertTrue(any("version bump" in e for e in
                            self.errors({"previous_versions": {"example": "1.0.1"}})))
        self.assertEqual(self.errors({"previous_versions": {"example": "1.0.0"}}), [])

    def test_manifest_catalog_and_missing_entrypoint(self):
        (self.root / "registry.json").write_text(json.dumps({"plugins": [{**self.manifest, "version": "1.0.0"}]}))
        self.assertTrue(any("differs from manifest" in e for e in self.errors()))
        (self.plugin / "Bar.qml").unlink()
        self.assertTrue(any("entry point missing" in e for e in self.errors()))

    def test_removed_shell_type_is_unknown(self):
        # AtmoFilePicker was removed from the shell (6f5d71402); panels naming
        # it no longer loaded. A misspelled Qt type is the same failure.
        for name in ("AtmoFilePicker", "Rectangel"):
            self.write(f"import QtQuick\nimport qs.Widgets\nItem {{ {name} {{ id: picker }} }}\n")
            self.assertTrue(any(f"unknown type {name}" in e for e in self.errors()), name)

    def test_resolvable_object_types_pass(self):
        (self.plugin / "Card.qml").write_text("import QtQuick\nItem {}\n")
        (self.plugin / "parts").mkdir()
        (self.plugin / "parts/Chip.qml").write_text("import QtQuick\nItem {}\n")
        self.write('import QtQuick\nimport QtQuick.Controls as QQC\nimport QtQuick.Layouts\nimport Quickshell\n'
                   'import qs.Widgets\nimport qs.Portals\nimport "parts"\n'
                   'RowLayout {\n  enum Mode { A, B }\n  component Pill: Rectangle {}\n  Pill {}\n  Card {}\n  Chip {}\n'
                   '  QQC.Button {}\n  PanelWindow {}\n  PortalFilePicker {}\n  AtmoIcon {}\n'
                   '  Behavior on opacity { NumberAnimation {} }\n'
                   '  function f() { if (x) { return { Key: 1 } } }\n}\n')
        self.assertEqual([e for e in self.errors() if "unknown type" in e], [])

    def test_implicit_directory_exports_qmldir_names(self):
        (self.plugin / "CardImpl.qml").write_text("import QtQuick\nItem {}\n")
        (self.plugin / "qmldir").write_text("PublicCard CardImpl.qml\n")
        self.write("import QtQuick\nItem { PublicCard {} CardImpl {} }\n")
        self.assertEqual([e for e in self.errors() if "unknown type" in e], [])

    def test_explicit_directory_does_not_export_hidden_filenames(self):
        parts = self.plugin / "parts"
        parts.mkdir()
        (parts / "CardImpl.qml").write_text("import QtQuick\nItem {}\n")
        (parts / "qmldir").write_text("PublicCard CardImpl.qml\n")
        self.write('import QtQuick\nimport "parts"\nItem { PublicCard {} CardImpl {} }\n')
        errors = [e for e in self.errors() if "unknown type" in e]
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("unknown type CardImpl", errors[0])

    def test_optional_modules_do_not_export_unselected_types(self):
        lexer = lint.load_lexer(lint.SHELL_ROOT)
        modules = self.root / "modules"
        for name, declaration in {
            "Theme": "optional import Theme.Dark\ndefault import Theme.Light\nimport Theme.Common\n",
            "Theme/Dark": "DarkDecoration Dark.qml\n",
            "Theme/Light": "LightDecoration Light.qml\n",
            "Theme/Common": "CommonDecoration Common.qml\n",
        }.items():
            directory = modules / name
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "qmldir").write_text(declaration)
        exports = lexer.ForeignModules(str(modules)).exports("Theme")
        self.assertEqual(set(exports), {"LightDecoration", "CommonDecoration"})

    def test_minimum_shell_version(self):
        self.manifest["minAtmospheraVersion"] = "0.7.0"
        self.write("import QtQuick\nimport qs.Commons\nItem { property color p: AtmoColor.mPrimary }\n")
        self.assertTrue(any("minAtmospheraVersion" in e for e in self.errors()))

    def test_entrypoint_query_string_is_supported(self):
        self.manifest["entryPoints"]["barWidget"] = "Bar.qml?v=2"
        self.write("import QtQuick\nItem {}\n")
        self.assertEqual(self.errors(), [])

    def test_directory_entrypoints_are_findings_and_not_qml_types(self):
        (self.plugin / "Directory.qml").mkdir()
        (self.plugin / "Directory.js").mkdir()
        self.manifest["entryPoints"] = {"barWidget": "Directory.qml", "main": "Directory.js"}
        self.write("import QtQuick\nItem { Directory {} }\n")
        errors = self.errors()
        self.assertEqual(len(errors), 3, errors)
        for finding in ("barWidget entry point missing", "main entry point missing", "unknown type Directory"):
            self.assertTrue(any(finding in error for error in errors), errors)

    def test_non_regular_entrypoint_is_not_read_as_source(self):
        os.mkfifo(self.plugin / "Pipe.qml")
        self.manifest["entryPoints"] = {"barWidget": "Pipe.qml"}
        self.write("import QtQuick\nItem {}\n")
        errors = self.errors()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("barWidget entry point missing", errors[0])

    def test_malformed_entrypoint_values_are_findings(self):
        for entry in (None, True, [], {}, "", "?v=1", "//[broken", "Bar\x00.qml", "/Bar.qml", "../Bar.qml"):
            with self.subTest(entry=entry):
                self.manifest["entryPoints"] = {"main": entry}
                self.manifest["actions"] = [{"id": "run", "label": "Run", "description": "Run it",
                                             "icon": "settings", "command": "atmosphera ipc private run"}]
                self.write("import QtQuick\nItem {}\n")
                errors = self.errors()
                self.assertEqual(len(errors), 2, errors)
                self.assertIn("unsafe main entry point", errors[0])
                self.assertIn("declared command actions require entryPoints.main", errors[1])

    def test_invalid_entrypoint_map_is_a_finding(self):
        for entries in (None, [], "Bar.qml", 17):
            with self.subTest(entries=entries):
                self.manifest["entryPoints"] = entries
                self.manifest["actions"] = []
                self.write("import QtQuick\nItem {}\n")
                errors = self.errors()
                self.assertEqual(len(errors), 1, errors)
                self.assertIn("entryPoints must be an object", errors[0])

    def test_non_object_manifest_is_a_finding(self):
        (self.plugin / "manifest.json").write_text("[]")
        errors = self.errors()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("manifest must be an object", errors[0])

    def test_wallpaper_entrypoint_is_a_qml_file(self):
        (self.plugin / "Wallpapers.qml").write_text("import QtQuick\nItem {}\n")
        self.manifest["entryPoints"]["wallpapers"] = "Wallpapers.qml"
        self.write("import QtQuick\nItem {}\n")
        self.assertEqual(self.errors(), [])
        (self.plugin / "Wallpapers.json").write_text("{}")
        (self.plugin / "Directory.qml").mkdir()
        for entry, reason in [(".", "must name a QML view"), ("Wallpapers.json", "must name a QML view"),
                              ("Directory.qml", "missing"), ("Missing.qml", "missing"),
                              ("../Wallpapers.qml", "unsafe")]:
            with self.subTest(entry=entry):
                self.manifest["entryPoints"]["wallpapers"] = entry
                self.write("import QtQuick\nItem {}\n")
                errors = self.errors()
                self.assertEqual(len(errors), 1, errors)
                self.assertIn(reason, errors[0])

    def test_a_plugin_the_shell_cannot_load_is_a_finding(self):
        string = {"type": "String"}
        for name, metadata, reason in (
                ("no metadata", None, "schema missing"),
                ("defaults only", {"defaultSettings": {"word": "x"}}, "schema missing"),
                ("other version", {"settingsSchema": {"version": 2, "fields": {}}}, "unsupported plugin settings descriptor"),
                ("undeclared default", {**NO_SETTINGS, "defaultSettings": {"word": "x"}}, "undeclared setting"),
                ("required without default", {"settingsSchema": {"version": 1, "fields": {"word": string}}}, "must be optional"),
                ("complete", {"settingsSchema": {"version": 1, "fields": {"word": string}}, "defaultSettings": {"word": "x"}}, None)):
            with self.subTest(name):
                self.manifest.pop("metadata", None)
                if metadata is not None:
                    self.manifest["metadata"] = metadata
                self.write("import QtQuick\nItem {}\n")
                for changes in (None, {"checked_plugins": [], "previous_versions": {}}):
                    errors = self.errors(changes)
                    self.assertEqual(len(errors), int(reason is not None), errors)
                    if reason:
                        self.assertIn(reason, errors[0])
                        self.assertIn("example/manifest.json: the shell can't load it", errors[0])

    def test_a_malformed_description_does_not_stop_the_check(self):
        other = self.root / "other"
        other.mkdir()
        (other / "manifest.json").write_text(json.dumps({"id": "other", "version": "1.0.0", "entryPoints": {}}))
        for field in ({"type": "Record", "fields": []}, {"type": "List", "element": 3}, {"type": "Record", "fields": {"a": None}},
                      {"type": []}, {"ref": []}, {"type": "String", "choices": 3}, 7, None):
            with self.subTest(field=field):
                self.manifest["metadata"] = {"settingsSchema": {"version": 1, "fields": {"x": field}}, "defaultSettings": {"x": "y"}}
                self.write("import QtQuick\nItem {}\n")
                errors = self.errors()
                self.assertEqual(len(errors), 2, errors)
                self.assertIn("example/manifest.json: the shell can't load it", errors[0])
                self.assertIn("other/manifest.json: the shell can't load it", errors[1])

    def test_a_config_file_needs_its_own_schema(self):
        self.write("import QtQuick\nItem {}\n")
        (self.plugin / "config.default.json").write_text("{}")
        self.assertEqual(len(self.errors()), 1, self.errors())
        self.assertIn("plugin config schema missing", self.errors()[0])

    def test_settings_the_shell_describes_itself_are_enough(self):
        overlays = json.loads((lint.SHELL_ROOT / "Configs/plugin-settings-overlays.json").read_text())["plugins"]
        plugin = self.root / "atmosphera-icons"
        plugin.mkdir()
        version = next(iter(overlays[plugin.name]))
        self.write("import QtQuick\nItem {}\n")
        for wanted, found in ((version, 0), ("999.0.0", 1)):
            (plugin / "manifest.json").write_text(json.dumps({"id": plugin.name, "version": wanted, "entryPoints": {}}))
            self.assertEqual(len(self.errors()), found, self.errors())

    def test_unchanged_legacy_plugin_does_not_block_unrelated_commit(self):
        self.write("import QtQuick\nimport qs.Widgets\nNIconButton {}\n")
        self.assertTrue(self.errors())
        self.assertEqual(self.errors({"checked_plugins": [], "previous_versions": {}}), [])


class InventoryRegression(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.work = Path(self.tmp.name)
        self.plugins = self.work / "plugins"
        for name in ("one", "two"):
            (self.plugins / name).mkdir(parents=True)
            (self.plugins / name / "manifest.json").write_text(json.dumps({"id": name, "version": "1.0.0", "metadata": NO_SETTINGS}))
            (self.plugins / name / "Main.qml").write_text("import QtQml\nQtObject {}\n")
        (self.plugins / "README.md").write_text("not a plugin")
        (self.plugins / "assets").mkdir()

    def run_checker(self, *arguments):
        result = subprocess.run([sys.executable, "-B", str(CHECKER), "--qml-dir", "/not-installed", *map(str, arguments)],
                                text=True, capture_output=True)
        return result.returncode, result.stdout.splitlines()[-1:], result.stderr

    def test_a_root_without_plugins_is_an_error(self):
        empty, file, locked = self.work / "empty", self.work / "file", self.work / "locked"
        empty.mkdir()
        (empty / "assets").mkdir()
        file.write_text("")
        locked.mkdir()
        locked.chmod(0)
        self.addCleanup(locked.chmod, 0o700)
        base = self.work / "base"
        base.mkdir()
        roots = {"missing": self.work / "missing", "empty": empty, "file": file}
        if os.geteuid() != 0:
            roots["unreadable"] = locked
        for name, root in roots.items():
            for options in ((), ("--base-root", base)):
                with self.subTest(root=name, options=options):
                    status, summary, stderr = self.run_checker("--root", root, *options)
                    self.assertEqual((status, stderr), (2, ""), summary)
                    self.assertTrue(summary[0].startswith("plugin lint: configuration/input error: "), summary)
                    self.assertIn(str(root), summary[0])
            with self.subTest(root=name, call="lint"), self.assertRaises((OSError, ValueError)):
                lint.lint(root)

    def test_inventory_lists_every_manifest(self):
        (self.plugins / "two/manifest.json").write_text("{")
        self.assertEqual([path.parent.name for path in lint.discover_inventory(self.plugins)], ["one", "two"])
        self.assertTrue(any("two/manifest.json: cannot read manifest" in error for error in lint.lint(self.plugins)))

    def test_summary_tells_what_was_checked(self):
        self.assertEqual(self.run_checker("--root", self.plugins),
                         (0, ["plugin compatibility: 0 problem(s) in 2 plugin(s)"], ""))
        base = self.work / "base"
        shutil.copytree(self.plugins, base)
        self.assertEqual(self.run_checker("--root", self.plugins, "--base-root", base),
                         (0, ["plugin compatibility: 0 problem(s) in 0 changed of 2 plugin(s)"], ""))
        shutil.rmtree(base / "two")
        self.assertEqual(self.run_checker("--root", self.plugins, "--base-root", base),
                         (0, ["plugin compatibility: 0 problem(s) in 1 changed of 2 plugin(s)"], ""))


class SourcePolicyRegression(unittest.TestCase):
    FIXTURES = CHECKER.parent / "fixtures/plugin-source-policy"

    def test_cli_retired_route_modes(self):
        self.plugin("example", {
            "First.js": ".import qs.Commons 1.0 as Core\nconst old = Core.AtmoColor\n",
            "Second.js": ".import qs.Commons 1.0 as Core\nconst old = Core.Style\n",
        })
        diagnostics = [
            f"{self.root}/example/First.js:2: retired plugin route qs.Commons.AtmoColor; use pluginApi.theme",
            f"{self.root}/example/Second.js:2: retired plugin route qs.Commons.Style; use pluginApi.theme",
        ]
        command = [sys.executable, "-B", str(CHECKER), "--root", str(self.root), "--qml-dir", "/not-installed"]
        for mode in ("warn", "enforce"):
            with self.subTest(mode=mode):
                result = subprocess.run([*command, "--retired-route-mode", mode],
                                        text=True, capture_output=True)
                self.assertEqual(result.stderr, "")
                self.assertEqual(result.returncode, int(mode == "enforce"))
                expected = ([f"Warning: {line}" for line in diagnostics] +
                            ["plugin compatibility: 0 problem(s), 2 warning(s) in 1 plugin(s)"] if mode == "warn" else
                            [*diagnostics, "plugin compatibility: 2 problem(s) in 1 plugin(s)"])
                self.assertEqual(result.stdout.splitlines(), expected)
                if mode == lint.RETIRED_ROUTE_MODE:
                    default = subprocess.run(command, text=True, capture_output=True)
                    self.assertEqual((default.returncode, default.stdout, default.stderr),
                                     (result.returncode, result.stdout, result.stderr))

        (self.root / "example" / "BadImport.js").write_text(".import Quickshell.Services.Pam 1.0 as Native\n")
        result = subprocess.run([*command, "--retired-route-mode", "warn"], text=True, capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.splitlines(), [
            f"{self.root}/example/BadImport.js:1: Quickshell import Quickshell.Services.Pam is not allowed for example",
            *(f"Warning: {line}" for line in diagnostics),
            "plugin compatibility: 1 problem(s), 2 warning(s) in 1 plugin(s)",
        ])

    def test_checked_fixture_roots(self):
        for fixture, expected in {
            "allowed": [],
            "retired": ["Legacy.qml:5: retired plugin route qs.Commons.AtmoColor; use pluginApi.theme"],
            "denied": ["BadImport.qml:3: Quickshell import Quickshell.Services.Pam is not allowed for fixture-denied"],
        }.items():
            with self.subTest(fixture=fixture):
                errors = lint.lint(self.FIXTURES / fixture, qml_dir="/not-installed")
                self.assertEqual([item.rsplit("/", 1)[-1] for item in errors], expected)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def plugin(self, plugin_id, files, entries=None):
        root = self.root / plugin_id
        root.mkdir(exist_ok=True)
        (root / "manifest.json").write_text(json.dumps({
            "id": plugin_id, "version": "1.0.0", "minAtmospheraVersion": "0.14.0",
            "entryPoints": entries or {}, "metadata": NO_SETTINGS,
        }))
        for name, source in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source)
        return root

    def source_findings(self, changes=None):
        return [error.replace(f"{self.root}/", "") for error in
                lint.lint(self.root, changes=changes, qml_dir=str(self.root / "absent"))]

    def test_exact_quickshell_grants_independent_of_installed_modules(self):
        grants = {
            "Hyprland": ("clipper", "hermes-ssh-chat", "screen-shot-and-record", "special-workspaces", "workspace-overview"),
            "Services.Pipewire": ("niri-windows-map", "privacy-indicator"),
            "Services.UPower": ("battery-actions", "battery-monitor-plus", "custom-battery"),
            "Services.Mpris": ("mpris-lyric", "niri-windows-map"),
            "Services.Notifications": ("niri-urgent-on-notification", "noctalia-supergfxctl"),
            "Services.Polkit": ("polkit-agent",),
        }
        for submodule, permitted in grants.items():
            uri = f"Quickshell.{submodule}"
            for plugin_id in (*permitted, "not-a-grantee"):
                self.plugin(plugin_id, {f"{submodule}.qml": f"import QtQuick\nimport {uri} 1.0 as Native\nItem {{}}\n"})
            self.plugin(permitted[0], {f"{submodule}Child.qml": f"import QtQuick\nimport {uri}.Extra\nItem {{}}\n"})
        wrong_id = self.root / "not-a-grantee" / "manifest.json"
        wrong_id.write_text(json.dumps({**json.loads(wrong_id.read_text()), "name": "clipper"}))
        self.assertEqual(self.source_findings(), sorted([
            finding for submodule, permitted in grants.items() for finding in (
                f"not-a-grantee/{submodule}.qml:2: Quickshell import Quickshell.{submodule} is not allowed for not-a-grantee",
                f"{permitted[0]}/{submodule}Child.qml:2: Quickshell import Quickshell.{submodule}.Extra is not allowed for {permitted[0]}",
            )
        ]))

    def test_payload_and_import_syntax_including_changed_mode(self):
        self.plugin("one", {
            "tests/Helper.js": '.import Quickshell.Services.Pam 1.0 as Native\n.import "../utils.mjs" as Utils\n',
            "utils.mjs": 'export { thing } from "Quickshell.Services.PowerProfiles";\nexport const local = 2;\n',
            "qmldir": 'module Example\noptional import Quickshell.Services.Greetd auto\ndepends Quickshell.Services.SystemTray 1.0\n',
            "Main.qml": 'import QtQuick\nimport ImvQml\nimport "tests" as Helpers\nItem {}\n',
        }, {"main": "Main.qml"})
        expected = [
            "one/qmldir:2: Quickshell import Quickshell.Services.Greetd is not allowed for one",
            "one/qmldir:3: Quickshell import Quickshell.Services.SystemTray is not allowed for one",
            "one/tests/Helper.js:1: Quickshell import Quickshell.Services.Pam is not allowed for one",
            "one/utils.mjs:1: Quickshell import Quickshell.Services.PowerProfiles is not allowed for one",
        ]
        self.assertEqual(self.source_findings(), expected)
        self.assertEqual(self.source_findings({"checked_plugins": ["one"]}), expected)
        self.assertEqual(self.source_findings({"checked_plugins": []}), [])

    def test_native_prefixed_mjs_filename_stays_local(self):
        self.plugin("one", {
            "entry.mjs": 'import { read } from "Quickshell.mjs";\nimport "Quickshell.Services.Pam";\n',
            "Quickshell.mjs": 'export const read = 42;\n',
        })
        self.assertEqual(self.source_findings(), [
            "one/entry.mjs:2: Quickshell import Quickshell.Services.Pam is not allowed for one",
        ])

    def test_var_scopes_catch_and_arrow(self):
        self.plugin("one", {
            "arrows.js": '''.import qs.Commons 1.0 as Core
function render() {
  const callback = () => { if (true) { var Core = {} } return Core.Style }
  return Core.Style
}
''',
            "catch.qml": '''import QtQuick
import qs.Commons
Item {
  function sameFunction() {
    try { throw 0 } catch (e) { var Style = {} }
    return Style
  }
  function otherFunction() { return Style }
}
''',
        })
        self.assertEqual(self.source_findings(), [
            "one/arrows.js:4: retired plugin route qs.Commons.Style; use pluginApi.theme",
            "one/catch.qml:8: retired plugin route qs.Commons.Style; use pluginApi.theme",
        ])

    def test_quoted_qml_paths_are_not_uri_grants(self):
        self.plugin("one", {
            "Main.qml": 'import QtQuick\nimport "parts" as Parts\nItem {}\n',
            "parts/Example.qml": 'import QtQuick\nimport ".." as Root\nimport "../.." as Escape\n'
                                 'import "/usr/lib/qt6/qml" as Absolute\nimport "file:///external" as Url\nItem {}\n',
            "parts/Other.qml": 'import QtQuick\nimport "helpers.js" as Helpers\nItem {}\n',
            "helpers.js": 'function answer() { return 42 }\n',
        })
        errors = self.source_findings()
        self.assertEqual([finding.split(":", 2)[:2] for finding in errors],
                         [["one/parts/Example.qml", line] for line in ("3", "4", "5")])

    def test_retired_core_routes_and_forwarded_receivers(self):
        self.plugin("one", {
            "View.qml": '''import QtQuick
import qs.Commons 1.0 as Core
import qs.Services.UI 1.0 as UI
import "helper.js" as Helper
Item {
  id: root
  property var settings: Core.Settings
  property var panels: UI.PanelService
  property var mainColor: Core["AtmoColor"]
  readonly property var side: root.settings?.["getBarPositionForScreen"]("DP-1")
  function open() { Helper.open(root.panels) }
  function local(panels) { panels.getPanel("private") }
  Connections { target: UI.ToastService }
  Component.onCompleted: { const bar = UI.BarService; bar.getTooltipDirection("DP-1") }
}
''',
            "helper.js": '''.import qs.Services.UI 1.0 as UI
function open(service) { const panel = service["getPanel"]("launcher"); panel.toggle() }
function toast() { UI.TooltipService.hide() }
''',
        }, {"barWidget": "View.qml"})
        findings = self.source_findings()
        for line in (
            "View.qml:9: retired plugin route qs.Commons.AtmoColor",
            "View.qml:10: retired plugin route qs.Commons.Settings.getBarPositionForScreen",
            "View.qml:13: retired plugin route qs.Services.UI.ToastService",
            "View.qml:14: retired plugin route qs.Services.UI.BarService.getTooltipDirection",
            "helper.js:2: retired plugin route qs.Services.UI.PanelService.getPanel",
            "helper.js:3: retired plugin route qs.Services.UI.TooltipService",
        ):
            self.assertTrue(any(finding.startswith(f"one/{line}; use ") for finding in findings), (line, findings))
        self.assertFalse(any("View.qml:12:" in finding for finding in findings), findings)

    def test_alias_reassignment_respects_statement_order(self):
        self.plugin("one", {
            "Main.qml": '''import QtQuick
import qs.Services.UI as UI
Item {
  function sample(local, flag) {
    let panels = UI.PanelService
    panels.getPanel("before")
    if (flag) panels = local
    panels.getPanel("after-conditional")
    if (flag) { let panels = local; panels = local }
    panels.getPanel("after-shadow")
    panels = local
    panels.getPanel("after-overwrite")
    const forwarded = panels
    forwarded.getPanel("forwarded-local")
    panels = UI.PanelService
    panels.getPanel("after-rebind")
  }
}
''',
            "script.mjs": '''import { PanelService } from "qs.Services.UI";
let panels = PanelService;
panels = {};
panels.getPanel("after-overwrite");
function untouched() { let panels = PanelService; panels.getPanel("untouched"); }
''',
            "branches.js": '''.import qs.Services.UI 1.0 as UI
function sample(local, flag) {
  var panels = UI.PanelService;
  if (flag)
    panels = local;
  panels.getPanel("after-unbraced-conditional");
  panels = local;
  while (flag()) {
    panels.getPanel("from-previous-iteration");
    panels = UI.PanelService;
  }
  if (flag()) {
    panels = local;
    panels.getPanel("after-branch-overwrite");
  }
}
''',
        })
        self.assertEqual(self.source_findings(), [
            f"one/{location}: retired plugin route qs.Services.UI.PanelService.getPanel; "
            "use pluginApi.requestShellPanel / pluginApi.isShellPanelOpen"
            for location in ("Main.qml:6", "Main.qml:8", "Main.qml:10", "Main.qml:16",
                             "branches.js:6", "branches.js:9", "script.mjs:5")
        ])

    def test_loop_body_groups_only_repeated_clauses(self):
        from plugin_source_policy import Source

        for text, repeated in (
            ("while (test) { body }", ("test",)),
            ("for (init; test; step) { body }", ("test", "step")),
            ("for (const key of iterable) { body }", ()),
        ):
            doc = Source(Path("loop.js"), text)
            header, body = (doc.tokens.index(token) for token in ("(", "{"))
            self.assertEqual(doc.loop_body(body, doc.tokens.index("body")), body)
            for name in ("init", "test", "step", "iterable"):
                if name in doc.tokens:
                    with self.subTest(text=text, token=name):
                        self.assertEqual(doc.loop_body(header, doc.tokens.index(name)),
                                         body if name in repeated else None)

    def test_loop_body_aliases_reach_repeated_headers(self):
        self.plugin("one", {
            "loops.js": '''.import qs.Services.UI 1.0 as UI
function whileLoop(local) {
  let panels = local;
  while ((panels.getPanel("while"))) { panels = UI.PanelService; }
}
function forLoop(local) {
  let panels = local;
  for (panels.getPanel("initializer");
       panels.getPanel("for");
       panels.getPanel("update")) {
    panels = UI.PanelService;
  }
}
function controls(local, allowed) {
  let panels = local;
  while (panels.getPanel("local")) { let panels = UI.PanelService; }
  for (; panels.getPanel("local");) { panels = allowed; }
  do { panels = UI.PanelService; } while (panels.getPanel("do"));
  panels = local;
  panels.getPanel("after-reset");
}
''',
        })
        self.assertEqual(self.source_findings(), [
            f"one/loops.js:{line}: retired plugin route qs.Services.UI.PanelService.getPanel; "
            "use pluginApi.requestShellPanel / pluginApi.isShellPanelOpen"
            for line in (4, 9, 10, 18)
        ])

    def test_regex_after_control_header_is_not_source(self):
        self.plugin("one", {
            "Main.qml": '''import QtQuick
import qs.Services.UI as UI
Item {
  function sample(flag, value) {
    if ((flag)) /* comment */ /UI.PanelService.getPanel/.test(value);
    while (flag) /[\\/]UI.PanelService.getPanel/.test(value);
    for (; flag;) /UI.PanelService.getPanel/.test(value);
    if (flag) /UI.PanelService.getPanel/.test(value); else /UI.PanelService.getPanel/.test(value);
    const nested = `${flag ? (() => { if (flag) /UI.PanelService.getPanel/.test(value); }) : 0}`;
    return value() / UI.PanelService.getPanel("division");
  }
  function member(obj, flag) { return obj.if(flag) / UI.PanelService.getPanel("division"); }
}
''',
        })
        self.assertEqual(self.source_findings(), [
            f"one/Main.qml:{line}: retired plugin route qs.Services.UI.PanelService.getPanel; "
            "use pluginApi.requestShellPanel / pluginApi.isShellPanelOpen"
            for line in (10, 12)
        ])

    def test_transitive_local_exports_and_shadowing(self):
        self.plugin("one", {
            "Main.qml": '''import QtQuick
import "./exports" as Local
import "relay.mjs" as Relay
Item {
  readonly property color p: Local.AtmoColor.p
  function run() { Relay.present() }
}
''',
            "exports/qmldir": 'import qs.Commons auto\n',
            "relay.mjs": 'export { present } from "./work.mjs";\n',
            "work.mjs": 'import { PanelService as Panels } from "qs.Services.UI";\n'
                        'export function present() { Panels.openLauncher(null) }\n',
        })
        self.assertEqual(self.source_findings(), [
            "one/Main.qml:5: retired plugin route qs.Commons.AtmoColor; use pluginApi.theme",
            "one/work.mjs:2: retired plugin route qs.Services.UI.PanelService.openLauncher; use pluginApi.requestLauncher",
        ])

    def test_plain_js_inherits_its_own_qml_imports(self):
        self.plugin("one", {
            "Native.qml": '''import QtQuick
import qs.Commons
import qs.Commons as Core
import "view.js" as View
import "explicit.js" as Explicit
import "library.js" as Library
import "module.mjs" as Module
Item {}
''',
            "Private.qml": '''import QtQuick
import "local" as Core
import "view.js" as View
import "worker.js" as Worker
Item { Component.onCompleted: View.pass() }
''',
            "local/qmldir": 'singleton Settings 1.0 Settings.qml\n',
            "local/Settings.qml": 'pragma Singleton\nimport QtQuick\nQtObject {}\n',
            "view.js": '''function paint() { return Core.AtmoColor.mPrimary }
function edge() { return Settings.getBarPositionForScreen("DP-1") }
function local(Core) { return Core.Style.background }
function pass() { Worker.read(Core.Settings) }
''',
            "worker.js": 'function read(receiver) { return receiver.getBarDensityForScreen("DP-1") }\n',
            "explicit.js": '.import QtQuick 2.0 as Quick\nfunction read() { return Core.Style.background }\n',
            "library.js": '.pragma library\nfunction read() { return Core.Style.background }\n',
            "module.mjs": 'export function read() { return Core.Style.background }\n',
        })
        self.assertEqual(self.source_findings(), [
            "one/view.js:1: retired plugin route qs.Commons.AtmoColor; use pluginApi.theme",
            "one/view.js:2: retired plugin route qs.Commons.Settings.getBarPositionForScreen; use pluginApi.layoutFor(item)",
        ])

    def test_qml_settings_import_precedence(self):
        read = 'QtObject { readonly property string edge: Settings.getBarPositionForScreen("DP-1") }\n'
        self.plugin("one", {
            "Settings.qml": "import QtQuick\nQtObject {}\n",
            "local/in/PrivateSettings.qml": '''pragma Singleton
import QtQuick
QtObject { function getBarPositionForScreen(screenName) { return "private" } }
''',
            "local/qmldir": "singleton Settings 1.0 in/PrivateSettings.qml\n",
            "Sibling.qml": "import QtQuick\nimport qs.Commons\n" + read,
            "PrivateLast.qml": 'import QtQuick\nimport qs.Commons\nimport "local"\n' + read,
            "NativeLast.qml": 'import QtQuick\nimport "local"\nimport qs.Commons\n' + read,
            "Qualified.qml": 'import QtQuick\nimport qs.Commons as Native\nimport "local"\n' +
                             read.replace("Settings.", "Native.Settings."),
            "PrivateQualified.qml": 'import QtQuick\nimport qs.Commons\nimport "local" as Private\n' +
                                    read.replace("Settings.", "Private.Settings."),
            "Lexical.qml": '''import QtQuick
import qs.Commons
QtObject { function local(Settings) { return Settings.getBarPositionForScreen("DP-1") } }
''',
            "Inline.qml": '''import QtQuick
import qs.Widgets
Item {
  component NPopupContextMenu: Item {}
  NPopupContextMenu {}
}
''',
        })
        self.assertEqual(self.source_findings(), [
            f"one/{name}: retired plugin route qs.Commons.Settings.getBarPositionForScreen; use pluginApi.layoutFor(item)"
            for name in ("NativeLast.qml:4", "Qualified.qml:4", "Sibling.qml:3")
        ])

    def test_density_policy_does_not_hide_render_reads(self):
        self.plugin("any-id", {
            "Main.qml": '''import QtQuick
import qs.Commons as C
Item {
  readonly property string visualDensity: C.Settings.data.bar.density
  function setDensity(next) {
    if (C.Settings.data.bar.density !== next)
      C.Settings.data.bar.density = next
  }
}
''',
        }, {"main": "Main.qml"})
        self.assertEqual(self.source_findings(), [
            "any-id/Main.qml:4: retired plugin route qs.Commons.Settings.data.bar.density; use pluginApi.layoutFor(item)",
        ])

    def test_density_snapshot_checks_calls_through_object_aliases(self):
        source = '''import QtQuick
import qs.Commons as Core
Item {
  id: root
  property alias owner: root
  property string saved
  function readDensity() { return Core.Settings.data.bar.density }
  function save(next) {
    root.saved = root.readDensity()
    Core.Settings.data.bar.density = next
  }
  function restore() { Core.Settings.data.bar.density = root.saved }
%s}
'''
        self.plugin("one", {
            "SaveOnly.qml": (source % "").replace("= root.readDensity()", "= owner.readDensity()"),
            "Render.qml": source % '  readonly property string visualDensity: owner.readDensity()\n',
        })
        self.assertEqual(self.source_findings(), [
            "one/Render.qml:7: retired plugin route qs.Commons.Settings.data.bar.density; use pluginApi.layoutFor(item)",
        ])


class RegistryRegression(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.manifest = {"id": "example", "version": "1.2.3", "metadata": NO_SETTINGS}
        (self.root / "example").mkdir()
        self.catalog = self.root / "registry.json"

    def errors(self, *entries):
        (self.root / "example/manifest.json").write_text(json.dumps(self.manifest))
        self.catalog.write_text(json.dumps({"plugins": entries}))
        return lint.lint(self.root, catalog=self.catalog, changes={"checked_plugins": []})

    def assert_problem(self, text, *entries):
        errors = self.errors(*entries)
        self.assertTrue(any(text in error for error in errors), errors)

    def test_valid_catalog_with_and_without_minimums(self):
        self.assertEqual(self.errors(self.manifest), [])
        self.manifest.update(minAtmospheraVersion="0.10.0", minNoctaliaVersion="4.99.1")
        self.assertEqual(self.errors(self.manifest), [])

    def test_membership_in_both_directions(self):
        self.assert_problem("example: manifest/catalog membership mismatch")
        self.assert_problem("orphan: manifest/catalog membership mismatch", self.manifest,
                            {"id": "orphan", "version": "1.0.0"})

    def test_duplicate_id(self):
        self.assert_problem("duplicate plugin IDs", self.manifest, self.manifest)

    def test_versions_match_including_presence(self):
        self.assert_problem("version differs from manifest", dict(self.manifest, version="1.2.2"))
        for key in ("minAtmospheraVersion", "minNoctaliaVersion"):
            with self.subTest(key=key):
                present = dict(self.manifest, **{key: "1.0.0"})
                self.assert_problem(f"{key} differs from manifest", present)
                missing = self.manifest.copy()
                self.manifest[key] = "1.0.0"
                self.assert_problem(f"{key} differs from manifest", missing)
                self.assert_problem(f"{key} differs from manifest", dict(missing, **{key: "2.0.0"}))
                del self.manifest[key]

    def test_matching_minimums_still_need_plain_versions(self):
        for key in ("minAtmospheraVersion", "minNoctaliaVersion"):
            for value in ("v4.0.0", "4.0", "4.0.0-rc1", None):
                with self.subTest(key=key, value=value):
                    self.manifest[key] = value
                    self.assert_problem(f"{key} must be plain x.y.z", self.manifest)
            del self.manifest[key]

    def test_noctalia_ceiling_is_not_an_atmosphera_ceiling(self):
        self.manifest["minAtmospheraVersion"] = "5.0.0"
        self.assertEqual(self.errors(self.manifest), [])
        self.manifest["minNoctaliaVersion"] = "5.0.0"
        self.assert_problem("minNoctaliaVersion major 5 exceeds 4", self.manifest)

    def test_explicit_catalog_cannot_be_missing(self):
        (self.root / "example/manifest.json").write_text(json.dumps(self.manifest))
        result = subprocess.run([sys.executable, "-B", str(CHECKER), "--root", str(self.root),
                                 "--catalog", str(self.catalog)], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("registry.json", result.stdout)


class ActionRegression(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.plugin = self.root / "example"
        self.plugin.mkdir()
        self.action = {"id": "show", "label": "Show example", "description": "Show the example.",
                       "icon": "terminal", "command": "atmosphera ipc plugin:example show"}
        self.manifest = {"id": "example", "version": "1.0.1", "minAtmospheraVersion": "0.10.0", "metadata": NO_SETTINGS,
                         "entryPoints": {"main": "Main.qml"}, "actions": [self.action]}
        self.source = 'import QtQuick\nimport Quickshell.Io\nItem { IpcHandler { target: "plugin:example"; function show() {} } }\n'

    def errors(self, changes=None):
        (self.plugin / "manifest.json").write_text(json.dumps(self.manifest))
        (self.plugin / "Main.qml").write_text(self.source)
        return lint.lint(self.root, changes=changes)

    def has_error(self, text):
        self.assertTrue(any(text in error for error in self.errors()), text)

    def text_argument(self):
        return {"name": "message", "label": "Message", "type": "text", "default": "hello"}

    def test_valid_action(self):
        self.assertEqual(self.errors(), [])

    def test_unknown_key(self):
        self.action["unknown"] = True
        self.has_error("unknown action key")

    def test_bad_id(self):
        self.action["id"] = "Bad"
        self.has_error("invalid action id")

    def test_missing_icon(self):
        self.action["icon"] = "this-icon-does-not-exist"
        self.has_error("missing icon")

    def test_no_main(self):
        self.manifest["entryPoints"] = {}
        self.has_error("require entryPoints.main")

    def panel_action(self):
        self.manifest["entryPoints"] = {"panel": "Panel.qml"}
        (self.plugin / "Panel.qml").write_text("import QtQuick\nItem {}\n")
        del self.action["command"]
        self.action["panel"] = "open"

    def test_panel_without_main(self):
        self.panel_action()
        self.assertEqual(self.errors(), [])

    def test_panel_without_panel_entry_point(self):
        self.panel_action()
        self.manifest["entryPoints"] = {}
        self.has_error("require entryPoints.panel")

    def test_panel_rejects_arbitrary_operation(self):
        self.panel_action()
        self.action["panel"] = "install"
        self.has_error("invalid panel operation")

    def test_panel_rejects_authored_command_or_arguments(self):
        for key, value in [("command", self.action["command"]), ("arguments", [])]:
            with self.subTest(key=key):
                if "panel" not in self.action:
                    self.panel_action()
                self.action[key] = value
                self.has_error("panel actions cannot specify command or arguments")
                del self.action[key]

    def test_panel_rejects_duplicate_operation(self):
        self.panel_action()
        self.manifest["actions"].append(dict(self.action, id="other"))
        self.has_error("duplicate composed command")

    def test_unknown_target(self):
        self.action["command"] = "atmosphera ipc plugin:missing show"
        self.has_error("unknown IPC target")

    def test_unknown_function(self):
        self.action["command"] = "atmosphera ipc plugin:example missing"
        self.has_error("unknown IPC function")

    def test_arity(self):
        self.action["arguments"] = [self.text_argument()]
        self.has_error("arity mismatch")

    def test_bool_parameter(self):
        self.action["arguments"] = [self.text_argument()]
        self.source = self.source.replace("function show()", "function show(flag: bool)")
        self.has_error("unsupported IPC parameter type")

    def test_number_parameter(self):
        self.action["arguments"] = [{"name": "seconds", "label": "Seconds", "type": "number", "default": 900, "min": 1}]
        for parameter in ("seconds: int", "seconds: string"):
            self.source = f'import QtQuick\nimport Quickshell.Io\nItem {{ IpcHandler {{ target: "plugin:example"; function show({parameter}) {{}} }} }}\n'
            self.assertEqual(self.errors(), [])

    def test_untyped_parameter(self):
        for argument in (self.text_argument(), {"name": "seconds", "label": "Seconds", "type": "number", "default": 900}):
            for annotation in ("", ": var"):
                with self.subTest(argument=argument["type"], annotation=annotation):
                    self.action["arguments"] = [argument]
                    self.source = f'import QtQuick\nimport Quickshell.Io\nItem {{ IpcHandler {{ target: "plugin:example"; function show(value{annotation}) {{}} }} }}\n'
                    self.has_error("unsupported IPC parameter type")

    def test_parameter_limit(self):
        for count in (10, 11):
            with self.subTest(count=count):
                self.action["arguments"] = [dict(self.text_argument(), name=f"arg{i}") for i in range(count)]
                params = ", ".join(f"arg{i}: string" for i in range(count))
                self.source = f'import QtQuick\nimport Quickshell.Io\nItem {{ IpcHandler {{ target: "plugin:example"; function show({params}) {{}} }} }}\n'
                if count > 10:
                    self.has_error("at most 10 IPC parameters")
                else:
                    self.assertEqual(self.errors(), [])

    def test_unsupported_return_type(self):
        self.source = self.source.replace("function show()", "function show(): date")
        self.has_error("unsupported IPC return type")

    def test_supported_return_types(self):
        original = self.source
        for annotation in ("", ": void", ": var", ": string", ": int", ": bool", ": real", ": color"):
            with self.subTest(annotation=annotation):
                self.source = original.replace("function show()", "function show()" + annotation)
                self.assertEqual(self.errors(), [])

    def test_duplicate_id(self):
        self.manifest["actions"].append(dict(self.action))
        self.has_error("duplicate action id")

    def test_duplicate_core_command(self):
        self.action["command"] = "atmosphera ipc controlCenter toggle"
        self.source = self.source.replace("plugin:example", "controlCenter").replace("function show()", "function toggle()")
        self.has_error("duplicate composed command")

    def test_choice_default(self):
        self.action["arguments"] = [{"name": "mode", "label": "Mode", "type": "choice", "default": "other",
                                     "choices": [{"value": "region", "label": "Region"}]}]
        self.has_error("invalid default")

    def test_number_range(self):
        self.action["arguments"] = [{"name": "seconds", "label": "Seconds", "type": "number", "default": 0, "min": 1}]
        self.has_error("invalid default")

    def test_actions_not_a_list(self):
        self.manifest["actions"] = {}
        self.has_error("actions must be a list")

    def test_import_minimum(self):
        self.source = "import qs.Services.Actions as Actions\n" + self.source
        self.manifest["minAtmospheraVersion"] = "0.9.3"
        self.has_error("qs.Services.Actions requires")
        self.manifest["minAtmospheraVersion"] = "0.9.4"
        self.has_error("qs.Services.Actions requires")
        self.manifest["minAtmospheraVersion"] = "0.10.0"
        self.assertEqual(self.errors(), [])

    def test_commented_import_does_not_require_minimum(self):
        self.source = "// import qs.Services.Actions\n" + self.source
        self.manifest["minAtmospheraVersion"] = "0.9.3"
        self.assertEqual(self.errors(), [])

    def test_semicolon_actions_import_requires_release(self):
        self.source = 'import qs.Services.Actions;\n' + self.source
        self.manifest['minAtmospheraVersion'] = '0.9.3'
        self.has_error('requires minAtmospheraVersion >= 0.10.0')
        self.manifest['minAtmospheraVersion'] = '0.10.0'
        self.assertEqual(self.errors(), [])

    def test_huge_numeric_default_is_rejected_without_overflow(self):
        self.source = self.source.replace('function show()', 'function show(value: string)')
        self.action['arguments'] = [dict(name='value', label='Value', type='number', default=10 ** 310)]
        self.has_error('invalid default')

    def test_unchanged_manifest_is_still_audited(self):
        self.action["id"] = "Bad"
        self.assertTrue(any("invalid action id" in error for error in
                            self.errors({"checked_plugins": [], "previous_versions": {}})))

    def test_scanner_ignores_comments_strings_and_nested_functions(self):
        self.source = '''import QtQuick
import Quickshell.Io
Item {
  // IpcHandler { target: "comment-only"; function show() {} }
  property string fake: 'IpcHandler { target: "string-only"; function show() {} }'
  IpcHandler {
    target: "plugin:example"
    function show(): string {
      function nested(flag: bool) {}
      return "}";
    }
  }
}
'''
        self.assertEqual(self.errors(), [])
        self.action["command"] = "atmosphera ipc plugin:example nested"
        self.has_error("unknown IPC function")
        for target in ("comment-only", "string-only"):
            self.action["command"] = f"atmosphera ipc {target} show"
            self.has_error("unknown IPC target")


class IndexRegression(unittest.TestCase):
    def snapshot(self, root):
        tree = subprocess.check_output(["git", "-C", str(root), "write-tree"], text=True, timeout=30).strip()
        archive = root / "snapshot.tar"
        with archive.open("wb") as output:
            subprocess.run(["git", "-C", str(root), "archive", tree, "--", "example"], stdout=output, check=True, timeout=30)
        snapshot = root / "snapshot"
        snapshot.mkdir(exist_ok=True)
        with tarfile.open(archive) as source:
            source.extractall(snapshot, filter="data")
        return snapshot

    def test_partial_staging_and_sensitive_file_exclusion(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["git", "init", "-q", str(root)], check=True, timeout=30)
            plugin = root / "example"
            plugin.mkdir()
            manifest = {"id": "example", "version": "1.0.0"}
            (plugin / "manifest.json").write_text(json.dumps(manifest))
            file = plugin / "file with spaces.qml"
            file.write_text("AtmoIconButton {}\n")
            (root / ".envrc").write_text("PRIVATE_TEST_VALUE=do-not-transfer\n")
            subprocess.run(["git", "-C", str(root), "add", "--", "example", ".envrc"], check=True, timeout=30)
            file.write_text("NIconButton {}\n")
            snapshot = self.snapshot(root)
            self.assertEqual((snapshot / "example/file with spaces.qml").read_bytes(), b"AtmoIconButton {}\n")
            self.assertFalse((snapshot / ".envrc").exists())
            self.assertEqual(lint.changes_from_snapshot(snapshot, root / "empty")["checked_plugins"], ["example"])

    def test_checker_accepts_good_index_and_rejects_retired_widget(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["git", "init", "-q", str(root)], check=True, timeout=30)
            plugin = root / "example"
            plugin.mkdir()
            (plugin / "manifest.json").write_text(json.dumps({"id": "example", "version": "1.0.0",
                "minAtmospheraVersion": "0.8.0", "entryPoints": {"barWidget": "Bar.qml"}, "metadata": NO_SETTINGS}))
            for widget, expected in (("AtmoIconButton", 0), ("NIconButton", 1)):
                (plugin / "Bar.qml").write_text(f"import QtQuick\nimport qs.Widgets\n{widget} {{}}\n")
                subprocess.run(["git", "-C", str(root), "add", "--", "example"], check=True, timeout=30)
                snapshot = self.snapshot(root)
                result = subprocess.run([sys.executable, "-B", str(CHECKER), "--root", str(snapshot)],
                                        capture_output=True, timeout=30)
                self.assertEqual(result.returncode, expected, result.stdout.decode() + result.stderr.decode())
                if expected:
                    self.assertIn(b"retired widget NIconButton", result.stdout)

    def test_snapshot_version_bump_and_documentation_only_change(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            current, base = root / "current", root / "base"
            for directory in (current, base):
                (directory / "example").mkdir(parents=True)
                (directory / "example/manifest.json").write_text('{"id":"example","version":"1.0.0"}')
                (directory / "example/file with spaces.qml").write_text("import QtQuick\nItem {}\n")
            (current / "example/README.md").write_text("documentation only")
            self.assertEqual(lint.changes_from_snapshot(current, base)["checked_plugins"], [])
            (current / "example/file with spaces.qml").write_text("import QtQuick\nItem { visible: false }\n")
            self.assertTrue(any("version bump" in e for e in lint.lint(current, changes=lint.changes_from_snapshot(current, base))))


if __name__ == "__main__":
    unittest.main(argv=[__file__, *remaining])
