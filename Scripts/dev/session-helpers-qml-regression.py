#!/usr/bin/env python3
"""Exercise QML session routing, accepted handoff and legacy retirement in a disposable profile."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
STRIPPED_SHA = '7c00b71417ef3182d4671622abec520ad4ace67f091b321856371867ab7b7b31'
EARLIER_SHAS = ('1a6c4aeda09bc15264c7a4c2eb031659bbb100e79d686c9510dd50234a7fdb35',
                'a3b1e06429bee78bc0930b58ee09cfd18f1765d4e1bad881ad22ab964d6ca40c')


class SessionQmlTests(unittest.TestCase):
    def write(self, name, contents):
        path = self.sandbox / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents)
        return path

    def singleton(self, name, contents):
        self.write(name, f'pragma Singleton\nimport QtQuick\nimport Quickshell\nSingleton {{\n{contents}\n}}\n')

    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix='session-qml-')
        self.addCleanup(work.cleanup)
        self.sandbox = Path(work.name)
        for name in ('Commons/SettingsPaths.qml', 'Services/Session/SessionHelpers.qml', 'Services/Compositor/NiriSessionInit.qml',
                     'Services/Compositor/NiriIpcStatus.qml', 'Services/Keyboard/InputMethodBinds.qml',
                     'Helpers/OwnedProcess.js', 'Helpers/OwnedProcessChild.qml', 'Helpers/OwnedProcessStream.qml',
                     'Helpers/CompositorEnvironment.js', 'Helpers/InputBindReceipts.js',
                     'Scripts/python/src/niri', 'Scripts/python/src/settings_profile.py',
                     'Scripts/python/src/session/helper_session.py', 'Configs/niri/atmosphera.kdl'):
            source = ROOT / name
            if name in ('Helpers/CompositorEnvironment.js', 'Scripts/python/src/settings_profile.py') and not source.is_file():
                continue  # Also run this regression against the pre-fix tree.
            dest = self.sandbox / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, dest)
            else:
                shutil.copyfile(source, dest)
        shutil.copyfile(ROOT / 'Scripts/dev/fixtures/session-helpers-qml.qml', self.sandbox / 'shell.qml')
        self.singleton('Commons/Settings.qml', '''readonly property string configDir: Quickshell.env("XDG_CONFIG_HOME") + "/"
property var data: ({"inputMethod": im, "bindings": {"environment": "none"}})
property var settings: QtObject {
  id: im
  property bool launchFcitx5: true
  property bool legacyI18nChecked: false
  property var switches: []
  property var nextKeys: []
}''')
        self.singleton('Commons/I18n.qml', 'function tr(key, params) { return key; }')
        self.singleton('Commons/Logger.qml', 'property var warnings: []\nfunction w(...parts) { warnings.push(parts.join(" ")); }\n'
                       + '\n'.join(f'function {method}(a, b, c, d, e) {{}}' for method in 'i d e'.split()))
        # A stream is destroyed after its exit was handled; bin/lose-worker waits for that.
        stream = self.sandbox / 'Helpers/OwnedProcessStream.qml'
        stream.write_text(stream.read_text().replace('import Quickshell.Io\n', 'import Quickshell\nimport Quickshell.Io\n')
                          .replace('  id: root\n', '''  id: root
  property var workerPid: null
  onStarted: workerPid = processId
  Component.onDestruction: {
    if (root.command.join(" ").includes("session-config.py"))
      Quickshell.execDetached(["touch", Quickshell.env("XDG_CONFIG_HOME") + "/worker-exited-" + workerPid]);
  }
'''))
        self.singleton('Services/UI/ToastService.qml', 'function showNotice(title, text) {}')
        self.singleton('Services/Compositor/CompositorService.qml', '''readonly property bool isNiri: true
readonly property bool isHyprland: false
readonly property bool isMango: false''')
        self.singleton('Services/Keyboard/InputMethodService.qml', '''readonly property bool fcitx5Available: true
readonly property var availableIMs: []
function validateSwitch(sw) { return ""; }
function switchRefusal(target) { return ""; }''')
        self.write('Services/Compositor/NiriSessionIpc.qml', '''import QtQuick
import Quickshell
import qs.Commons
import "../../Helpers/OwnedProcess.js" as OwnedProcess
Item {
  id: root
  readonly property bool stateApiAvailable: true
  readonly property int peerPid: -1
  function activate(path, done) {
    if (Quickshell.env("SESSION_PROBE_MODE") === "migration-race")
      Settings.data.inputMethod.switches = [{keys: ["mod1+SPACEBAR"], target: "edited"}];
    OwnedProcess.run(root, ["sh", "-c", 'if [ -e "$2/lose-before-accept" ]; then /usr/bin/rm "$2/lose-before-accept"; lose-worker || exit 1; fi; if [ -e "$2/reject" ]; then exit 1; fi; cp "$1" "$2/accepted"', "sh", path, Quickshell.env("XDG_CONFIG_HOME")], null,
                     function (result) { done(result.success, result.error); });
  }
}''')
        self.write('Scripts/python/src/session/session-helpers.py', f'''import os, sys
from pathlib import Path
sys.path.insert(0, {str(ROOT / 'Scripts/python/src/session')!r})
from helper_fcitx import startup_conflicts
if '--niri-config' in sys.argv:
    base = Path(sys.argv[-1])
    for path, line in startup_conflicts(base, base.parent):
        sys.exit(f"{{path}}:{{line}} launches fcitx5")
''')
        self.write('config/niri/config.kdl', 'include "nested.kdl"\n')
        self.write('config/niri/nested.kdl', '// Initially no startup conflict.\n')
        self.write('bin/niri', '#!/bin/sh\nif [ "$2" = "--config" ]; then exit 0; fi\nexit 3\n').chmod(0o700)
        self.write('bin/lose-worker', '''#!/bin/sh
# Stop the running worker, and return once the shell has handled its exit.
worker=$(pgrep -o -f -- "--directory $XDG_CONFIG_HOME/niri") || exit 1
kill -TERM "$worker"
for attempt in $(seq 200); do
  [ ! -e "$XDG_CONFIG_HOME/worker-exited-$worker" ] || exit 0
  sleep 0.05
done
exit 1
''').chmod(0o700)
        self.write('bin/rm', '''#!/bin/sh
case "$*" in
  *atmosphera-i18n.kdl)
  if [ -e "$XDG_CONFIG_HOME/lose-worker" ]; then lose-worker || exit 1; fi
  if [ -e "$XDG_CONFIG_HOME/reinstate" ]; then echo 'include "atmosphera-i18n.kdl"' >> "$XDG_CONFIG_HOME/niri/atmosphera-session.kdl"; fi
  if [ -e "$XDG_CONFIG_HOME/reject-recovery" ]; then touch "$XDG_CONFIG_HOME/reject"; fi
  if [ -e "$XDG_CONFIG_HOME/fail-remove" ]; then
    /usr/bin/rm "$XDG_CONFIG_HOME/fail-remove"
    exit 42
  fi;;
esac
exec /usr/bin/rm "$@"
''').chmod(0o700)

    def run_probe(self, mode, *, niri=False, desktop=''):
        env = os.environ.copy()
        for key in ('WAYLAND_DISPLAY', 'DISPLAY', 'HYPRLAND_INSTANCE_SIGNATURE', 'LABWC_PID', 'SWAYSOCK'):
            env.pop(key, None)
        for name in ('home', 'runtime', 'cache', 'data', 'state'):
            (self.sandbox / name).mkdir(mode=0o700, exist_ok=True)
        env.update(HOME=str(self.sandbox / 'home'), XDG_RUNTIME_DIR=str(self.sandbox / 'runtime'),
                   XDG_CONFIG_HOME=str(self.sandbox / 'config'), XDG_CACHE_HOME=str(self.sandbox / 'cache'),
                   XDG_DATA_HOME=str(self.sandbox / 'data'), XDG_STATE_HOME=str(self.sandbox / 'state'),
                   XDG_CURRENT_DESKTOP=desktop, NIRI_SOCKET='fixture' if niri else '',
                   HYPRLAND_INSTANCE_SIGNATURE='',
                   SESSION_PROBE_MODE=mode, QT_QPA_PLATFORM='offscreen',
                   PATH=f'{self.sandbox / "bin"}:{env["PATH"]}')
        result = subprocess.run(['qs', '-p', str(self.sandbox / 'shell.qml')], env=env,
                                capture_output=True, text=True, timeout=20)
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, output)
        self.assertIn('SESSION_PROBE: PASS', output)
        self.assertNotIn('SESSION_PROBE_FAIL', output)

    def test_each_accepted_handoff_reconciles_even_if_path_is_unchanged(self):
        self.run_probe('handoff', niri=True)

    def test_mango_desktop_support_before_facade_initialization(self):
        for desktop, mode in (('mango', 'supported'), ('wlroots:Mango', 'supported'), ('wlroots:sway', 'unsupported')):
            with self.subTest(desktop=desktop):
                self.run_probe(mode, desktop=desktop)

    def test_failed_removal_restores_include_then_retry_commits_once(self):
        original = (ROOT / 'Configs/niri/atmosphera-i18n.kdl').read_text()
        self.assertEqual(hashlib.sha256(original.encode()).hexdigest(), STRIPPED_SHA)
        self.write('config/original', original)
        self.write('config/niri/atmosphera-i18n.kdl', original)
        self.write('config/fail-remove', '')
        self.run_probe('migration', niri=True)

    def test_shipped_layer_does_not_repeat_and_every_version_is_known(self):
        shipped = (ROOT / 'Configs/niri/atmosphera-i18n.kdl').read_text()
        binds = [line for line in shipped.splitlines() if line.endswith('{') and '+' in line]
        self.assertEqual([line.split()[:2] for line in binds], [['Alt+Space', 'repeat=false'], ['Ctrl+Space', 'repeat=false']])
        # A version the service doesn't know would be kept as a hand-edited file.
        service = (ROOT / 'Services/Keyboard/InputMethodBinds.qml').read_text()
        for sha in (*EARLIER_SHAS, hashlib.sha256(shipped.encode()).hexdigest()):
            self.assertIn(f'"{sha}"', service)

    def test_removal_outlives_the_worker(self):
        # First the late removal fails and the include returns; then it succeeds
        # and the conversion is published although its worker is gone.
        original = (ROOT / 'Configs/niri/atmosphera-i18n.kdl').read_text()
        for name in ('config/original', 'config/niri/atmosphera-i18n.kdl'):
            self.write(name, original)
        for name in ('config/fail-remove', 'config/lose-worker'):
            self.write(name, '')
        self.run_probe('migration', niri=True)

    def test_worker_lost_before_the_removal_started_brings_the_include_back(self):
        original = (ROOT / 'Configs/niri/atmosphera-i18n.kdl').read_text()
        for name in ('config/original', 'config/niri/atmosphera-i18n.kdl'):
            self.write(name, original)
        self.write('config/lose-before-accept', '')
        self.run_probe('migration-not-started', niri=True)

    def test_retirement_reports_a_config_that_is_not_applied(self):
        self.write('config/niri/atmosphera-i18n.kdl', (ROOT / 'Configs/niri/atmosphera-i18n.kdl').read_text())
        for name in ('config/lose-worker', 'config/reject-recovery'):
            self.write(name, '')
        self.run_probe('migration-unapplied', niri=True)

    def test_retirement_reports_an_include_the_user_put_back(self):
        self.write('config/niri/atmosphera-i18n.kdl', (ROOT / 'Configs/niri/atmosphera-i18n.kdl').read_text())
        self.write('config/reinstate', '')
        self.run_probe('migration-reinstated', niri=True)

    def test_shortcuts_edit_during_retirement_keeps_user_switch_and_counts_only_new_chord(self):
        original = (ROOT / 'Configs/niri/atmosphera-i18n.kdl').read_text()
        self.write('config/niri/atmosphera-i18n.kdl', original)
        self.run_probe('migration-race', niri=True)


if __name__ == '__main__':
    unittest.main()
