#!/usr/bin/env python3
"""Run the actual ColorSchemeService with controlled scan completions."""

import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from fixture_profile import without_shell_overrides
from workspace_guard import require_disk_backed_paths


ROOT = Path(__file__).resolve().parents[2]
THEMING = ROOT / 'Services/Theming'

SETTINGS = """
import QtQuick
import Quickshell
QtObject {
  property string configDir: Quickshell.shellDir + "/profile/"
  function getDefaultValue(path) {
    if (path === "colorSchemes.predefinedScheme")
      return Quickshell.env("SCAN_DEFAULT");
    return undefined;
  }
  property QtObject data: QtObject {
    property QtObject colorSchemes: QtObject {
      property bool darkMode: true
      property bool useWallpaperColors: false
      property bool syncGsettings: false
      property string predefinedScheme: "Shared"
    }
    property QtObject templates: QtObject {
      property var activeTemplates: []
      property bool enableUserTheming: false
    }
  }
}
"""

PERSISTENCE_SETTINGS = """
import ConfigQml 1.0
import Quickshell

Singleton {
  id: root
  readonly property string configDir: Quickshell.shellDir + "/profile/"
  readonly property alias store: owner
  readonly property var data: owner.values

  function getDefaultValue(path) {
    if (path === "colorSchemes.predefinedScheme")
      return Quickshell.env("SCAN_DEFAULT");
    return undefined;
  }

  SettingsSources {
    id: routes
    settingsFile: root.configDir + "settings.json"
    overridesDirectory: root.configDir + "settings"
  }

  ConfigStore {
    id: owner
    autoSave: false
    evidenceDirectory: root.configDir + "evidence"
    schema: SettingsSchema {
      homeDirectory: "/inert/home"
      defaultFont: "Test Sans"
      fixedFont: "Test Mono"
    }
    sources: routes.sources
    onStatusChanged: {
      if (status === ConfigStore.Error) {
        console.error("SCAN FAIL: settings initialization: " + error);
        Qt.exit(1);
      }
    }
  }
}
"""

OWNED = """
.pragma library
var pending = [];
function run(parent, command, input, complete) {
    pending.push({command: command, input: input, complete: complete});
}
function command() {
    if (pending.length !== 1)
        throw new Error("expected exactly one outstanding process, saw " + pending.length);
    return pending[0].command;
}
function finish(success, output, exitCode) {
    command();
    const request = pending.shift();
    request.complete({success: success, exitCode: exitCode, stdout: output, stderr: "", error: "fixture failure"});
}
"""

QML = """
import QtQuick
import Quickshell
import qs.Commons
import qs.Services.Theming
import "Helpers/OwnedProcess.js" as Workers

ShellRoot {
  id: root
  readonly property var service: ColorSchemeService
  readonly property string downloaded: service.downloadedSchemesDirectory
  readonly property string bundled: service.schemesDirectory
  readonly property string newPath: downloaded + "/Shared/Shared.json"
  readonly property string original: bundled + "/Shared/Shared.json"
  readonly property string custom: downloaded + "/Custom/Custom.json"
  readonly property string newline: downloaded + "/Theme\\nName/Theme\\nName.json"
  readonly property string defaultName: Settings.getDefaultValue("colorSchemes.predefinedScheme")
  readonly property string fallback: bundled + "/" + defaultName + "/" + defaultName + ".json"
  readonly property var files: [original, newPath, newline, custom]
  readonly property string scenario: Quickshell.env("SCAN_CASE")
  property var calls: []
  property int step: 0
  property bool downloading: false
  property string downloadingScheme: ""
  property string downloadError: ""
  property string inventoryError: ""
  property var inventoryRetry: null

  function check(condition, message) {
    if (!condition)
      throw new Error(message);
  }

  function beginScenario() {
    if (scenario === "write-policy") {
      checkWritePolicy();
      console.log("SCAN PASS");
      Qt.quit();
      return;
    }
    if (scenario.startsWith("persistence-")) {
      if (Settings.store.ready)
        checkPersistence();
      return;
    }
    if (scenario === "inventory-feedback") {
      checkInventoryFeedback();
      console.log("SCAN PASS");
      step = 6;
      Qt.quit();
      return;
    }
    if (scenario === "listing") {
      const results = [];
      inspectListing([null, {type: "file", path: "a.json", download_url: "https://fixture/a"}], results);
      inspectListing([{type: "file", download_url: "https://fixture/b"}], results);
      check(results.join(",") === "false,false", "invalid directory entries did not settle once per request");
      console.log("SCAN PASS");
      step = 6;
      Qt.quit();
      return;
    }
    if (scenario === "mutations") {
      root.checkMutations();
      console.log("SCAN PASS");
      step = 6;
      Qt.quit();
      return;
    }
    if (scenario === "real") {
      service.loadColorSchemes();
      step = 5;
      return;
    }
    if (scenario === "queue") {
      service.schemes = [original, newPath];
      service.loadColorSchemes(result => calls.push(result.success));
      service.loadColorSchemes(result => calls.push(result.success));
      check(service.scanning, "scan did not enter running state");
      check(Workers.pending[0].input === null, "scan sent an unexpected stdin payload");
      check(Workers.command().slice(-4).join("|") === "mkdir|-p|--|" + downloaded,
        "first stage was not mkdir for downloaded schemes");
      Workers.finish(true, "");
      const command = Workers.command();
      check(command.includes("-L") && command[command.length - 1] === "-print0",
        "find did not request NUL-delimited paths");
      service.setPredefinedScheme(original);
      step = 4;
      return;
    }
    // Identical display names with two distinct authored sources.
    service.schemes = [newPath, original];
    service.setPredefinedScheme(original);
    step = 1;
  }

  function checkWritePolicy() {
    check(!service._needsPredefinedSchemeWrite(defaultName, defaultName, false),
      "restoring an unchanged name requests a write");
    check(service._needsPredefinedSchemeWrite(fallback, defaultName, false),
      "normalizing a legacy path must request a write");
    check(service._needsPredefinedSchemeWrite(defaultName, defaultName, true),
      "an explicit selection must request a write even when the name matches");
  }

  function checkPersistence() {
    step = 6;
    const legacy = scenario === "persistence-legacy";
    const explicit = scenario === "persistence-explicit";
    check(Settings.data.colorSchemes.predefinedScheme === (legacy ? fallback : defaultName),
      "fixture did not load the expected initial setting");
    check(Settings.data.colorSchemes.useWallpaperColors === (Quickshell.env("SCAN_WALLPAPER_COLORS") === "1"),
      "fixture did not load the expected wallpaper mode");
    service.loadColorSchemes(undefined, !explicit);
    Workers.finish(true, "");
    Workers.finish(true, fallback + "\\0");
    check(service.schemes.includes(fallback), "scan did not discover the expected palette");
    if (explicit)
      service.setPredefinedScheme(defaultName);
    // Wait for the settings worker to settle before inspecting its output file.
    Settings.store.save(result => {
      if (result.status !== "saved" && result.status !== "nothing_to_save") {
        console.error("SCAN FAIL: settings save returned " + JSON.stringify(result));
        Qt.exit(1);
        return;
      }
      console.log("SCAN PASS");
      Qt.quit();
    });
  }

  function inspectListing(items, results) {
    getAllFilesRecursive({}, items, [], null, success => results.push(success));
  }

  function checkInventoryFeedback() {
    const notices = [];
    downloading = true;
    finishDownload("Shared", request => notices.push(request), {
      success: true,
      inventory: {success: false},
      refreshInventory: callback => calls.push(callback)
    });
    check(!downloading && notices.length === 1 && notices[0].kind === "error"
      && notices[0].description.includes("download-success-description")
      && notices[0].description.includes("inventory-refresh-failed"),
      "saved download did not explain the failed scan");
    retryInventory();
    check(downloading && calls.length === 1 && Workers.pending.length === 0,
      "refresh did not retry inventory independently");
    calls[0]({success: true});
    check(!downloading && !inventoryRetry && !inventoryError, "successful refresh did not clear the error");
  }

  function finishFirstScan(data) {
    check(data.dark.mPrimary === "#112233", "newer selection did not apply while scanning");
    Workers.finish(true, files.join("\\0") + "\\0");
    check(service.scanning, "scanning cleared while a request was queued");
    checkInventory();
    step = 2;
  }

  function readSavedPrimary() {
    colorReader.reload();
    const text = colorReader.text();
    return text ? JSON.parse(text).mPrimary.toLowerCase() : "";
  }

  function checkInventory() {
    check(service.schemes[0] === custom && service.schemes[1] === newPath
      && service.schemes.includes(newline)
      && !service.schemes.some(path => path.includes(".atmosphera-scheme-stage-"))
      && !service.schemes.includes(downloaded + "/loose.json"),
      "incorrect result ordering, staging visibility or filename parsing");
  }

  function checkMutations() {
    service.schemes = [newPath, original, fallback];
    service.setPredefinedScheme(original);
    const selection = service.selectionRevision();
    service.loadColorSchemes();
    Workers.finish(true, "");
    Workers.finish(true, [newPath, original, fallback].join("\\0") + "\\0");
    check(service.selectionRevision() === selection, "refreshing the same source invalidated the pending download");
    Settings.data.colorSchemes.darkMode = false;
    check(service.selectionRevision() === selection, "dark mode refresh changed the selection receipt");
    const members = [{path: "Shared.json", url: "https://raw.githubusercontent.com/user's%20literal"}];
    service.downloadScheme("Shared", members, selection, result => calls.push(result.success));
    check(Workers.command().join("|").endsWith("scheme_files.py|install"), "install did not run the owned helper");
    const request = JSON.parse(Workers.pending[0].input);
    check(request.root === downloaded && request.name === "Shared" && request.files[0].url === members[0].url,
      "download request did not preserve the literal input");
    service.setPredefinedScheme(fallback);
    Workers.finish(true, "");
    check(calls.length === 0, "download completed before its inventory refresh");
    Workers.finish(true, "");
    Workers.finish(true, [newPath, original, fallback].join("\\0") + "\\0");
    check(Settings.data.colorSchemes.predefinedScheme === defaultName,
      "download completion overwrote a newer selection");

    service.setPredefinedScheme(newPath);
    service.deleteScheme("Shared", result => calls.push(result.success && !result.inventory.success));
    check(Workers.command().join("|").endsWith("scheme_files.py|delete"), "delete did not run the owned helper");
    check(JSON.parse(Workers.pending[0].input).name === "Shared", "delete did not submit its name as data");
    service.setPredefinedScheme(newPath);
    Settings.data.colorSchemes.darkMode = true;
    Workers.finish(true, "");
    check(!service.schemes.includes(newPath), "confirmed deletion left the old row available");
    Workers.finish(false, "");
    check(Settings.data.colorSchemes.predefinedScheme === defaultName
      && calls.join(",") === "true,true", "failed scan hid a committed deletion or left the deleted source active");

    service.downloadScheme("Shared", members, service.selectionRevision(),
      result => calls.push(!result.success && result.inventory.success));
    Workers.finish(false, "", 124);
    check(calls.length === 2 && Workers.command().includes("mkdir"),
      "uncertain worker outcome did not request an inventory refresh");
    Workers.finish(true, "");
    Workers.finish(true, [newPath, original, fallback].join("\\0") + "\\0");
    check(service.schemes.includes(newPath) && calls.join(",") === "true,true,true"
      && Settings.data.colorSchemes.predefinedScheme === defaultName,
      "timeout did not reconcile inventory or changed the chosen theme");

    service.setPredefinedScheme(newPath);
    let retry = null;
    service.deleteScheme("Shared", result => {
      check(!result.success && !result.inventory.success, "did not report the uncertain delete and failed scan");
      retry = result.refreshInventory;
    });
    Workers.finish(false, "", 124);
    Workers.finish(false, "");
    check(service.schemes.includes(newPath) && Settings.data.colorSchemes.predefinedScheme === "Shared",
      "a failed scan was treated as evidence of deletion");
    retry(result => check(result.success, "retry did not report the successful scan"));
    check(Workers.command().includes("mkdir"), "retried the deletion instead of the scan");
    Workers.finish(true, "");
    Workers.finish(true, [original, fallback].join("\\0") + "\\0");
    check(!service.schemes.includes(newPath) && Settings.data.colorSchemes.predefinedScheme === defaultName,
      "retry did not reconcile the deletion that committed before timeout");
  }

  Timer {
    interval: 25
    running: true
    repeat: true
    onTriggered: {
      try {
        const data = service.lastPredefinedSchemeData;
        if (step === 0) {
          root.beginScenario();
        } else if (step === 1 && data) {
          check(data.light.mPrimary === "#334455", "wrong explicitly selected source");
          // Wait for the chosen dark palette to reach disk before changing mode.
          if (root.readSavedPrimary() !== "#112233")
            return;
          Settings.data.colorSchemes.darkMode = false;
          step = 3;
        } else if (step === 4 && data) {
          root.finishFirstScan(data);
        } else if (step === 2 && Workers.pending.length) {
          check(Workers.command().includes("mkdir"), "second scan ran out of order");
          Workers.finish(false, "");
          check(calls.join(",") === "true,false" && !service.scanning,
            "queued scans did not each settle once in order");
          check(data.dark.mPrimary === "#112233", "stale scan changed the selected source");
          console.log("SCAN PASS");
          stop();
          Qt.quit();
        } else if (step === 5 && !service.scanning) {
          root.checkInventory();
          console.log("SCAN PASS");
          stop();
          Qt.quit();
        } else if (step === 3 && data) {
          // Read the output file as the consumer, after the light palette was saved.
          const color = root.readSavedPrimary();
          if (color !== "#334455" && color !== "#aabbcc")
            return;
          check(color === "#334455", "dark-mode toggle applied the other same-name source: " + color);
          console.log("SCAN PASS");
          stop();
          Qt.quit();
        }
      } catch (error) {
        console.error("SCAN FAIL: " + error.message);
        stop();
        Qt.quit();
      }
    }
  }

  FileView {
    id: colorReader
    path: service.colorsJsonFilePath
    preload: false
    blockAllReads: true
    printErrors: false
  }
}
"""


def singleton(directory, name, qml):
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / 'qmldir').open('a') as module:
        module.write(f'singleton {name} 1.0 {name}.qml\n')
    (directory / f'{name}.qml').write_text('pragma Singleton\n' + qml)


def create_shell(root, case, default_name):
    theming = root / 'Services/Theming'
    singleton(theming, 'ColorSchemeService',
              (THEMING / 'ColorSchemeService.qml').read_text().removeprefix('pragma Singleton\n'))
    shutil.copy2(THEMING / 'SchemeSnapshot.js', theming)
    commons = root / 'Commons'
    if case.startswith('persistence-'):
        singleton(commons, 'Settings', PERSISTENCE_SETTINGS)
        with (commons / 'qmldir').open('a') as module:
            for name in ('SettingsSchema', 'SettingsSources'):
                shutil.copy2(ROOT / 'Commons' / f'{name}.qml', commons)
                module.write(f'{name} 1.0 {name}.qml\n')
    else:
        singleton(commons, 'Settings', SETTINGS)
    singleton(root / 'Commons', 'Logger', 'import QtQuick\nQtObject {'
              'function i(a,b,c) {} function d(a,b,c) {} '
              'function e(a,b,c,d) {} function w(a,b,c) {} }')
    singleton(root / 'Commons', 'I18n', 'import QtQuick\nQtObject { function tr(s) { return s } }')
    singleton(root / 'Services/UI', 'ToastService', 'import QtQuick\nQtObject {'
              'function showNotice(a,b,c,d) {} function showError(a,b) {} }')
    singleton(theming, 'AppThemeService', 'import QtQuick\nQtObject {'
              'function generateFromPredefinedScheme(scheme) {} }')
    singleton(theming, 'TemplateProcessor', 'import QtQuick\nQtObject {'
              'function isTemplateEnabled(name) { return true } }')
    (root / 'Helpers').mkdir()
    if case == 'real':
        for name in ('OwnedProcess.js', 'OwnedProcessChild.qml'):
            shutil.copy2(ROOT / 'Helpers' / name, root / 'Helpers')
    else:
        (root / 'Helpers/OwnedProcess.js').write_text(OWNED)
    shell = root / 'shell.qml'
    downloader = (ROOT / 'Modules/Panels/Settings/Tabs/ColorScheme/SchemeDownloader.qml').read_text()
    start = downloader.index('  function getAllFilesRecursive')
    listing = downloader[start:downloader.index('  function downloadSchemeFiles', start)]
    start = downloader.index('  function finishDownload')
    feedback = downloader[start:downloader.index('  function isSchemeInstalled', start)]
    shell.write_text('import Quickshell.Io\n' +
                     QML.replace('ShellRoot {', 'ShellRoot {\n' + listing + feedback, 1))
    palette_text = (ROOT / 'Assets/ColorScheme/Noctalia-default/Noctalia-default.json').read_text()
    for branch, dark, light in (('Assets/ColorScheme', '#112233', '#334455'),
                                ('profile/colorschemes', '#778899', '#aabbcc')):
        path = root / branch / 'Shared/Shared.json'
        path.parent.mkdir(parents=True)
        palette = json.loads(palette_text)
        palette['dark']['mPrimary'] = dark
        palette['light']['mPrimary'] = light
        path.write_text(json.dumps(palette))
    for name in ('Custom', 'Theme\nName'):
        path = root / 'profile/colorschemes' / name / f'{name}.json'
        path.parent.mkdir()
        path.write_text(palette_text)
    if case == 'real':
        path = root / 'profile/colorschemes/.atmosphera-scheme-stage-fixture/ready/Private.json'
        path.parent.mkdir(parents=True)
        path.write_text(palette_text)
        (root / 'profile/colorschemes/loose.json').write_text(palette_text)
    fallback = root / 'Assets/ColorScheme' / default_name / f'{default_name}.json'
    fallback.parent.mkdir()
    shutil.copy2(ROOT / 'Assets/ColorScheme' / default_name / fallback.name, fallback)
    (root / 'profile/colors.json').write_text('{"mPrimary": "#000000"}')
    return shell


class ColorSchemeScan(unittest.TestCase):
    def run_case(self, case, wallpaper_colors=False):
        require_disk_backed_paths(os.environ.get('TMPDIR', ''))
        with TemporaryDirectory(dir=os.environ['TMPDIR']) as temp:
            root = Path(temp)
            for name in ('home', 'cache', 'runtime', 'state', 'data'):
                (root / name).mkdir(mode=0o700)
            default_name = json.loads((ROOT / 'Configs/defaults.json').read_text())['colorSchemes']['predefinedScheme']
            shell = create_shell(root, case, default_name)
            if case.startswith('persistence-'):
                settings = {}
                if not wallpaper_colors:
                    settings['useWallpaperColors'] = False
                if case == 'persistence-legacy':
                    path = root / 'Assets/ColorScheme' / default_name / f'{default_name}.json'
                    settings['predefinedScheme'] = str(path)
                if settings:
                    (root / 'profile/settings.json').write_text(json.dumps({'colorSchemes': settings}))
            env = dict(without_shell_overrides(), QT_QPA_PLATFORM='offscreen', HOME=str(root / 'home'),
                       XDG_RUNTIME_DIR=str(root / 'runtime'), XDG_CACHE_HOME=str(root / 'cache'),
                       XDG_STATE_HOME=str(root / 'state'), XDG_DATA_HOME=str(root / 'data'),
                       SCAN_CASE=case, SCAN_DEFAULT=default_name,
                       SCAN_WALLPAPER_COLORS=str(int(wallpaper_colors)))
            try:
                run = subprocess.run(['qs', '-p', str(shell), '--no-color'], env=env,
                                     capture_output=True, text=True, timeout=20)
            except subprocess.TimeoutExpired as error:
                colors = (root / 'profile/colors.json').read_text()
                self.fail(f'fixture did not settle; saved colors: {colors}\n{error.stdout!r}\n{error.stderr!r}')
            log = run.stdout + run.stderr
            self.assertEqual(run.returncode, 0, log)
            self.assertIn('SCAN PASS', log)
            if case.startswith('persistence-'):
                override = root / 'profile/settings/colorSchemes.json'
                if case == 'persistence-default':
                    self.assertFalse(override.exists(), 'startup created a colorSchemes.json override')
                else:
                    self.assertTrue(override.is_file(), f'{case} did not write a colorSchemes.json override')
                    self.assertEqual(json.loads(override.read_text()), {'predefinedScheme': default_name})

    def test_predefined_scheme_write_policy(self):
        self.run_case('write-policy')

    def test_startup_does_not_author_default_predefined_scheme(self):
        for wallpaper_colors in (False, True):
            with self.subTest(wallpaper_colors=wallpaper_colors):
                self.run_case('persistence-default', wallpaper_colors)

    def test_startup_persists_legacy_path_normalization(self):
        self.run_case('persistence-legacy', wallpaper_colors=True)

    def test_explicit_same_name_selection_persists(self):
        self.run_case('persistence-explicit')

    def test_same_name_selection_survives_dark_mode_change(self):
        self.run_case('selection')

    def test_scan_processes_queue_and_keep_custom_first(self):
        self.run_case('queue')

    def test_real_scan_preserves_filename_with_newline(self):
        self.run_case('real')

    def test_mutation_callbacks_only_apply_current_selection(self):
        self.run_case('mutations')

    def test_malformed_github_listing_settles_once(self):
        self.run_case('listing')

    def test_saved_download_explains_and_retries_failed_inventory(self):
        self.run_case('inventory-feedback')


if __name__ == '__main__':
    unittest.main()
