#!/usr/bin/env python3
"""Run the actual ColorSchemeService with controlled scan completions."""

import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from workspace_guard import require_disk_backed_paths


ROOT = Path(__file__).resolve().parents[2]
THEMING = ROOT / 'Services/Theming'

SETTINGS = """
import QtQuick
import Quickshell
QtObject {
  property string configDir: Quickshell.shellDir + "/profile/"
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

OWNED = """
.pragma library
var pending = [];
function run(parent, command, input, complete) {
    if (input !== null)
        throw new Error("scan sent an unexpected stdin payload");
    pending.push({command: command, complete: complete});
}
function command() {
    if (pending.length !== 1)
        throw new Error("expected exactly one outstanding process, saw " + pending.length);
    return pending[0].command;
}
function finish(success, output) {
    command();
    const request = pending.shift();
    request.complete({success: success, stdout: output, stderr: "", error: "fixture failure"});
}
"""

QML = """
import QtQuick
import Quickshell
import qs.Commons
import qs.Services.Theming
import "Helpers/OwnedProcess.js" as Workers

ShellRoot {
  id: fixture
  readonly property var service: ColorSchemeService
  readonly property string downloaded: service.downloadedSchemesDirectory
  readonly property string bundled: service.schemesDirectory
  readonly property string newPath: downloaded + "/Shared/Shared.json"
  readonly property string original: bundled + "/Shared/Shared.json"
  readonly property string custom: downloaded + "/Custom/Custom.json"
  readonly property string newline: downloaded + "/Theme\\nName/Theme\\nName.json"
  readonly property var files: [original, newPath, newline, custom]
  readonly property string scenario: Quickshell.env("SCAN_CASE")
  property var calls: []
  property int step: 0

  function check(condition, message) {
    if (!condition)
      throw new Error(message);
  }

  function beginScenario() {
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

  function finishFirstScan(data) {
    check(data.dark.mPrimary === "#112233", "newer selection did not apply while scanning");
    Workers.finish(true, files.join("\\0") + "\\0");
    check(service.scanning, "scanning cleared while a request was queued");
    checkInventory();
    step = 2;
  }

  function checkInventory() {
    check(service.schemes[0] === custom && service.schemes[1] === newPath
      && service.schemes.includes(newline), "incorrect result ordering or filename parsing");
  }

  Timer {
    interval: 25
    running: true
    repeat: true
    onTriggered: {
      try {
        const data = service.lastPredefinedSchemeData;
        if (step === 0) {
          fixture.beginScenario();
        } else if (step === 1 && data) {
          check(data.light.mPrimary === "#334455", "wrong explicitly selected source");
          Settings.data.colorSchemes.darkMode = false;
          step = 3;
        } else if (step === 4 && data) {
          fixture.finishFirstScan(data);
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
          fixture.checkInventory();
          console.log("SCAN PASS");
          stop();
          Qt.quit();
        } else if (step === 3 && data) {
          // Read the output file as the consumer, after the light palette was saved.
          const color = colorReader.adapter.mPrimary.toString();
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
    watchChanges: true
    onFileChanged: reload()
    printErrors: false
    JsonAdapter { property color mPrimary: "#000000" }
  }
}
"""


def singleton(directory, name, qml):
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / 'qmldir').open('a') as module:
        module.write(f'singleton {name} 1.0 {name}.qml\n')
    (directory / f'{name}.qml').write_text('pragma Singleton\n' + qml)


def create_shell(root, case):
    theming = root / 'Services/Theming'
    singleton(theming, 'ColorSchemeService',
              (THEMING / 'ColorSchemeService.qml').read_text().removeprefix('pragma Singleton\n'))
    shutil.copy2(THEMING / 'SchemeSnapshot.js', theming)
    singleton(root / 'Commons', 'Settings', SETTINGS)
    singleton(root / 'Commons', 'Logger', 'import QtQuick\nQtObject {'
              'function i(a,b,c) {} function d(a,b,c) {} '
              'function e(a,b,c,d) {} function w(a,b,c) {} }')
    singleton(root / 'Commons', 'I18n', 'import QtQuick\nQtObject { function tr(s) { return s } }')
    singleton(root / 'Services/UI', 'ToastService', 'import QtQuick\nQtObject {'
              'function showNotice(a,b,c,d) {} function showError(a,b) {} }')
    for name in ('AppThemeService', 'TemplateProcessor'):
        singleton(theming, name, 'import QtQuick\nQtObject {}')
    (root / 'Helpers').mkdir()
    if case == 'real':
        for name in ('OwnedProcess.js', 'OwnedProcessChild.qml'):
            shutil.copy2(ROOT / 'Helpers' / name, root / 'Helpers')
    else:
        (root / 'Helpers/OwnedProcess.js').write_text(OWNED)
    shell = root / 'shell.qml'
    shell.write_text('import Quickshell.Io\n' + QML)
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
    (root / 'profile/colors.json').write_text('{"mPrimary": "#000000"}')
    return shell


class ColorSchemeScan(unittest.TestCase):
    def run_case(self, case):
        require_disk_backed_paths(os.environ.get('TMPDIR', ''))
        with TemporaryDirectory(dir=os.environ['TMPDIR']) as temp:
            root = Path(temp)
            for name in ('home', 'cache', 'runtime', 'state', 'data'):
                (root / name).mkdir(mode=0o700)
            shell = create_shell(root, case)
            env = dict(os.environ, QT_QPA_PLATFORM='offscreen', HOME=str(root / 'home'),
                       XDG_RUNTIME_DIR=str(root / 'runtime'), XDG_CACHE_HOME=str(root / 'cache'),
                       XDG_STATE_HOME=str(root / 'state'), XDG_DATA_HOME=str(root / 'data'),
                       SCAN_CASE=case)
            try:
                run = subprocess.run(['qs', '-p', str(shell), '--no-color'], env=env,
                                     capture_output=True, text=True, timeout=20)
            except subprocess.TimeoutExpired as error:
                self.fail(f'fixture did not settle: {error.stdout!r}\n{error.stderr!r}')
            log = run.stdout + run.stderr
            self.assertEqual(run.returncode, 0, log)
            self.assertIn('SCAN PASS', log)

    def test_same_name_selection_survives_dark_mode_change(self):
        self.run_case('selection')

    def test_scan_processes_queue_and_keep_custom_first(self):
        self.run_case('queue')

    def test_real_scan_preserves_filename_with_newline(self):
        self.run_case('real')


if __name__ == '__main__':
    unittest.main()
