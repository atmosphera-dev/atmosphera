#!/usr/bin/env python3
"""Test the QML snippet service with real niri validation and controlled IPC."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[2]

SHELL = '''import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Services.Compositor
import qs.Services.Keyboard

ShellRoot {
  id: root
  property string phase: "discover"

  function check(condition, message) {
    if (!condition)
      throw new Error(message);
  }

  function receive(success, error) {
    const service = NiriSnippetsService;
    const rows = service.entries;
    const enabled = Settings.data.compositor.niri.enabledSnippets;
    if (phase === "enable") {
      check(success && error === "", "valid snippet rejected: " + error);
      check(rows[1].enabled && !rows[1].pending && enabled.join(",") === "luch-picker.kdl", "enable was not settled");
      check(Receipt.loads === 1 && Receipt.regenerations === 1, "handoff must precede one bindings refresh");
      phase = "invalid";
      service.setSnippetEnabled("broken-test.kdl", true, receive);
      return;
    }
    if (phase === "invalid") {
      check(!success && error.includes("not-a-niri-option"), "missing niri diagnostic: " + error);
      check(!rows[0].enabled && !rows[0].pending && rows[0].error === error, "invalid snippet state");
      check(Receipt.loads === 1 && Receipt.regenerations === 1 && enabled.join(",") === "luch-picker.kdl", "invalid snippet side effect");
      phase = "ipc-rejected";
      Receipt.refuse = true;
      service.setSnippetEnabled("luch-picker.kdl", false, receive);
      return;
    }
    if (phase === "ipc-rejected") {
      check(!success && error === "handoff rejected", "IPC refusal disappeared: " + error);
      check(rows[1].enabled && rows[1].error === error && Receipt.regenerations === 1, "IPC refusal changed the saved enable state");
      rollbackCheck.running = true;
      return;
    }
    if (phase === "save-rejected") {
      check(!success && error.includes("fixture-write-failed"), "failed save was acknowledged: " + error);
      check(rows[1].enabled && enabled.join(",") === "luch-picker.kdl", "failed save changed the enabled selection");
      check(Receipt.regenerations === 1 && Receipt.loads === 4, "failed save did not restore the previous handoff");
      rollbackCheck.running = true;
      return;
    }
    check(phase === "disable" && success && enabled.length === 0 && !rows[1].enabled, "could not disable");
    check(Receipt.loads === 5 && Receipt.regenerations === 2, "disable did not refresh bindings");
    console.log("NIRI_SNIPPETS_SERVICE: PASS");
    Qt.quit();
  }

  Process {
    id: rollbackCheck
    command: ["grep", "-Fq", "luch-picker.kdl", NiriSessionInit.sessionConfig]
    onExited: (code, status) => {
      root.check(code === 0 && status === 0, "IPC refusal left the candidate wrapper on disk");
      Receipt.refuse = false;
      Receipt.failSave = root.phase === "ipc-rejected";
      root.phase = Receipt.failSave ? "save-rejected" : "disable";
      NiriSnippetsService.reset(root.receive);
    }
  }

  Timer {
    interval: 10
    repeat: true
    running: root.phase === "discover"
    onTriggered: {
      const rows = NiriSnippetsService.entries;
      if (rows.length !== 2)
        return;
      root.check(rows[0].id === "broken-test.kdl" && rows[1].name === "Luch picker blur", "sorted metadata");
      root.check(!rows[0].enabled && !rows[1].enabled, "snippets must default off");
      root.check(NiriSnippetsService.nextEnabledSnippets(["b.kdl", "a.kdl"], "a.kdl", true).join(",") === "a.kdl,b.kdl", "enable is idempotent");
      root.phase = "enable";
      NiriSnippetsService.setSnippetEnabled("luch-picker.kdl", true, root.receive);
      root.check(NiriSnippetsService.entries[1].pending && !NiriSnippetsService.entries[1].enabled, "toggle went on before IPC");
    }
  }
  Component.onCompleted: {
    if (typeof NiriSnippetsService === "undefined") {
      root.phase = "missing";
      console.error("NiriSnippetsService is unavailable");
      Qt.callLater(Qt.quit);
    } else {
      NiriSnippetsService.init();
    }
  }
}
'''

SETTINGS = '''readonly property var data: ({
  compositor: { niri: niri }, bindings: { environment: "none" }
})
property QtObject values: QtObject { id: niri; property var enabledSnippets: [] }
function createEditor(path) {
  return {
    apply: function (selection, complete) {
      Qt.callLater(function () {
        if (Receipt.failSave) {
          complete({status: "failed", error: {code: "fixture-write-failed"}});
          return;
        }
        niri.enabledSnippets = selection;
        complete({status: "saved"});
      });
    },
    discard: function () {}
  };
}
'''

BRIDGE = '''import QtQuick
import qs.Commons
Item {
  readonly property bool stateApiAvailable: true
  readonly property int peerPid: -1
  function activate(path, done) {
    const enabledBeforeHandoff = Settings.data.compositor.niri.enabledSnippets.length;
    if ((!Receipt.loads && enabledBeforeHandoff !== 0) || (Receipt.loads && enabledBeforeHandoff !== 1))
      throw new Error("settings changed before handoff");
    Receipt.loads += 1;
    Qt.callLater(done, !Receipt.refuse, Receipt.refuse ? "handoff rejected" : "");
  }
}
'''


class ServiceTest(unittest.TestCase):
    def test_validates_and_loads_before_persisting(self):
        with tempfile.TemporaryDirectory(prefix='ns-') as location:
            root = Path(location)
            for path in (
                'Services/Compositor/NiriSnippetsService.qml', 'Services/Compositor/NiriSessionInit.qml',
                'Services/Compositor/NiriIpcStatus.qml', 'Helpers/OwnedProcess.js', 'Helpers/OwnedProcessChild.qml',
                'Helpers/OwnedProcessStream.qml', 'Helpers/CompositorEnvironment.js',
                'Scripts/python/src/niri', 'Scripts/python/src/path_watch.py', 'Scripts/python/src/settings_profile.py',
                'Scripts/python/src/session/helper_session.py', 'Configs/niri/atmosphera.kdl',
            ):
                source = SOURCE / path
                if source.is_dir():
                    shutil.copytree(source, root / path)
                elif source.is_file():  # Before the change, the QML consumer reports the missing singleton.
                    (root / path).parent.mkdir(exist_ok=True, parents=True)
                    shutil.copyfile(source, root / path)

            def write(name, text):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding='utf-8')

            def singleton(name, body):
                write(name, f'pragma Singleton\nimport QtQuick\nimport Quickshell\nimport qs.Commons\nSingleton {{\n{body}\n}}\n')

            singleton('Commons/Settings.qml', SETTINGS)
            singleton('Commons/Logger.qml', 'function w(category, message) {}')
            singleton('Commons/Receipt.qml', '''property int loads: 0
property int regenerations: 0
property bool refuse: false
property bool failSave: false''')
            singleton('Services/Keyboard/InputMethodBinds.qml', 'function regenerate() { Receipt.regenerations += 1; }')
            write('Services/Compositor/NiriSessionIpc.qml', BRIDGE)
            write('shell.qml', SHELL)
            write('config/niri/config.kdl', 'prefer-no-csd\n')
            write('config/atmosphera/niri.d/luch-picker.kdl', '// name: Luch picker blur\nprefer-no-csd\n')
            write('config/atmosphera/niri.d/broken-test.kdl', 'not-a-niri-option {}\n')
            for name in ('r', 'cache', 'data', 'state'):
                (root / name).mkdir(mode=0o700)
            env = os.environ | dict(QT_QPA_PLATFORM='offscreen', HOME=str(root), NIRI_SOCKET=str(root / 'niri.sock'),
                                    XDG_CONFIG_HOME=str(root / 'config'), XDG_RUNTIME_DIR=str(root / 'r'),
                                    XDG_CACHE_HOME=str(root / 'cache'), XDG_DATA_HOME=str(root / 'data'),
                                    XDG_STATE_HOME=str(root / 'state'), XDG_DATA_DIRS=str(root / 'data'))
            env.pop('WAYLAND_DISPLAY', None)
            result = subprocess.run(['dbus-run-session', '--', 'timeout', '--kill-after=2', '12',
                                     'qs', '-p', str(root), '--no-color'],
                                    capture_output=True, text=True, timeout=18, env=env)
            log = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, log)
            self.assertIn('NIRI_SNIPPETS_SERVICE: PASS', log)
            self.assertNotIn('Error:', log)
            self.assertNotIn('luch-picker.kdl', (root / 'config/niri/atmosphera-session.kdl').read_text())


if __name__ == '__main__':
    unittest.main(verbosity=2)
