#!/usr/bin/env python3
"""File chooser state that must survive bad input, slow workers and lost outputs.

Guest only. Runs the real chooser services and window in a private headless sway
session with its own bus and profile, so it never touches the guest's desktop:

TMPDIR=<disk workspace>/tmp python3 -B Scripts/dev/filechooser-reliability-regression.py

Needs qs, sway, swaymsg and dbus-run-session.
FILECHOOSER_SOURCE selects another source tree, for running these cases against
a parent commit, and FILECHOOSER_EVIDENCE an existing folder to keep each case's
logs in. A case that holds a worker waits for that exact worker to finish before
it asserts that the late result changed nothing.
"""

import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
from tempfile import TemporaryDirectory
import time
import unittest

from workspace_guard import require_disk_backed_paths


ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(os.environ.get('FILECHOOSER_SOURCE', ROOT)).resolve()
FIXTURE = ROOT / 'Scripts/dev/fixtures/filechooser-reliability.qml'
DEADLINE = 20

# Chooser workers all start through `timeout`. This stands in for it on PATH and
# keeps the finished result of a held kind back until the case releases it.
HOLDER = r'''#!/usr/bin/env bash
case "$*" in
  *"any(e.name.startswith"*) kind=folder ;;
  *"unavailable parent"*) kind=path ;;
  *"os.path.isabs(p) and os.path.isdir(p)"*) kind=remembered ;;
  *) exec /usr/bin/timeout "$@" ;;
esac
[ -e "$RELIABILITY_HOLD/$kind" ] || exec /usr/bin/timeout "$@"
output=$(/usr/bin/timeout "$@"; printf 'x%s' "$?")
: > "$RELIABILITY_HOLD/$kind.held.$$"
while [ -e "$RELIABILITY_HOLD/$kind" ] && [ -d "$RELIABILITY_HOLD" ]; do sleep 0.02; done
printf '%s' "${output%x*}"
exit "${output##*x}"
'''


def eventually(read, accepts, describe):
    end = time.monotonic() + DEADLINE
    while True:
        value = read()
        if accepts(value):
            return value
        if time.monotonic() > end:
            raise AssertionError(f'{describe}: last seen {value!r}')
        time.sleep(0.05)


def group_members(leader):
    """Running processes of a group, also after its leader has gone."""
    members = []
    for stat in Path('/proc').glob('[0-9]*/stat'):
        try:
            state, _, group = stat.read_text().rsplit(')', 1)[1].split()[:3]
        except OSError:
            continue
        if int(group) == leader and state != 'Z':
            members.append(int(stat.parent.name))
    return members


def end_group(leader):
    """dbus-run-session does not pass a signal on to the sway it started."""
    for number in (signal.SIGTERM, signal.SIGKILL):
        end = time.monotonic() + 10
        while group_members(leader):
            try:
                os.killpg(leader, number)
            except ProcessLookupError:
                break
            if time.monotonic() > end:
                break
            time.sleep(0.05)


def end_live_sessions(number, frame):
    """unittest skips its cleanups when a signal or `timeout` ends the run."""
    for chooser in list(Chooser.live):
        chooser.stop()
    raise KeyboardInterrupt


class Chooser:
    """One private session. Profile and fixtures outlive a restarted shell."""

    live = set()

    def __init__(self, base):
        self.base = base
        self.files = base / 'files'
        self.hold_dir = base / 'hold'
        self.memory_file = base / 'cache/filechooser.json'
        self.processes = []
        for name in ('files', 'hold', 'bin', 'home', 'config', 'cache', 'state', 'data', 'tmp', 'r'):
            (base / name).mkdir(mode=0o700)
        holder = base / 'bin/timeout'
        holder.write_text(HOLDER)
        holder.chmod(0o755)
        self.tree = base / 'shell'
        shutil.copytree(SOURCE, self.tree, symlinks=True, ignore=shutil.ignore_patterns('.git', 'node_modules'))
        (self.tree / 'reliability.qml').write_text(FIXTURE.read_text())
        settings = json.loads((SOURCE / 'Configs/defaults.json').read_text())
        settings['general']['animationDisabled'] = True
        settings['general']['showChangelogOnStartup'] = False
        (base / 'config/settings.json').write_text(json.dumps(settings))
        self.env = dict(os.environ, HOME=str(base / 'home'), TMPDIR=str(base / 'tmp'),
                        XDG_CONFIG_HOME=str(base / 'config'), XDG_CACHE_HOME=str(base / 'cache'),
                        XDG_STATE_HOME=str(base / 'state'), XDG_DATA_HOME=str(base / 'data'),
                        XDG_RUNTIME_DIR=str(base / 'r'),
                        ATMOSPHERA_CONFIG_DIR=str(base / 'config') + '/', ATMOSPHERA_CACHE_DIR=str(base / 'cache') + '/',
                        ATMOSPHERA_STATE_DIR=str(base / 'state') + '/',
                        ATMOSPHERA_SETTINGS_FILE=str(base / 'config/settings.json'), ATMOSPHERA_DEBUG='0',
                        WLR_BACKENDS='headless', WLR_RENDERER='pixman', WLR_LIBINPUT_NO_DEVICES='1',
                        QT_QPA_PLATFORM='wayland', QT_QUICK_BACKEND='software',
                        RELIABILITY_HOLD=str(self.hold_dir), PATH=f"{base / 'bin'}:{os.environ['PATH']}")
        for name in ('WAYLAND_DISPLAY', 'DISPLAY', 'NIRI_SOCKET', 'SWAYSOCK', 'HYPRLAND_INSTANCE_SIGNATURE',
                     'LABWC_PID', 'XDG_CURRENT_DESKTOP', 'DBUS_SESSION_BUS_ADDRESS', 'QT_IM_MODULE'):
            self.env.pop(name, None)

    def launch(self, command, log):
        self.live.add(self)
        with (self.base / log).open('a') as output:
            process = subprocess.Popen(command, cwd=self.base, env=self.env, stdout=output, stderr=subprocess.STDOUT,
                                       start_new_session=True)
        self.processes.append(process)
        return process

    def start_session(self):
        environment = self.base / 'session.env'
        (self.base / 'sway.conf').write_text(
            f'exec env -0 > {environment}.new && mv {environment}.new {environment}\n')
        self.launch(['dbus-run-session', '--', 'sway', '-c', str(self.base / 'sway.conf')], 'sway.log')
        eventually(environment.exists, bool, 'sway session')
        for line in environment.read_bytes().decode().split('\0'):
            name, _, value = line.partition('=')
            if name in ('WAYLAND_DISPLAY', 'SWAYSOCK', 'DBUS_SESSION_BUS_ADDRESS'):
                self.env[name] = value

    def start_shell(self):
        self.shell = self.launch(['qs', '-p', str(self.tree / 'reliability.qml'), '--no-color'], 'shell.log')
        eventually(self.answers, bool, 'fixture shell')

    def answers(self):
        """Whether the shell is up. A tree that cannot load fails at once, with its reason."""
        if self.shell.poll() is not None or 'Failed to load configuration' in self.log_text():
            raise AssertionError(f'the shell did not load:\n{self.log_text()}')
        return self.call('1 + 1').get('value') == 2

    def log_text(self):
        return (self.base / 'shell.log').read_text(errors='replace')

    def stop_shell(self):
        self.shell.terminate()
        self.shell.wait(timeout=DEADLINE)

    def stop(self):
        shutil.rmtree(self.hold_dir, ignore_errors=True)
        for process in reversed(self.processes):
            end_group(process.pid)
            process.wait(timeout=10)
        self.live.discard(self)

    def sway(self, *command):
        subprocess.run(['swaymsg', '--', *command], env=self.env, check=True, capture_output=True, timeout=DEADLINE)

    def call(self, code):
        # In parentheses, since qs splits an argument written as [a, b] into several.
        run = subprocess.run(['qs', '-p', str(self.tree / 'reliability.qml'), 'ipc', 'call', 'reliability', 'run', f'({code})'],
                             env=self.env, capture_output=True, text=True, timeout=DEADLINE)
        try:
            return json.loads(run.stdout)
        except ValueError:
            return {'error': run.stdout + run.stderr}

    def run(self, code):
        reply = self.call(code)
        if 'error' in reply:
            raise AssertionError(f"{code}: {reply['error']}")
        return reply['value']

    def wait(self, code, expected=True):
        return eventually(lambda: self.call(code), lambda reply: reply.get('value') == expected, f'{code} == {expected!r}')

    def open(self, method='open', app='dev.reliability', **options):
        self.run(f'root.open({json.dumps(method)}, {json.dumps(options)}, {json.dumps(app)})')

    def ready(self):
        self.wait('root.request.browser.status', 'ready')

    # Workers -------------------------------------------------------------
    def hold(self, kind):
        (self.hold_dir / kind).touch()

    def held(self, kind, count=1):
        found = eventually(lambda: sorted(self.hold_dir.glob(f'{kind}.held.*')), lambda rows: len(rows) >= count,
                           f'{count} held {kind} worker(s)')
        return [int(path.name.rsplit('.', 1)[1]) for path in found]

    def release(self, kind):
        """Let held workers finish and wait until the shell has heard from each."""
        workers = [int(path.name.rsplit('.', 1)[1]) for path in self.hold_dir.glob(f'{kind}.held.*')]
        (self.hold_dir / kind).unlink()
        eventually(lambda: [pid for pid in workers if Path(f'/proc/{pid}').exists()], lambda left: not left,
                   f'{kind} workers to exit')
        for path in self.hold_dir.glob(f'{kind}.held.*'):
            path.unlink()
        for _ in range(2):
            seen = self.run('root.probes')
            self.run('root.startProbe()')
            self.wait('root.probes', seen + 1)

    def script_errors(self):
        """Uncaught errors the shell logged from the chooser's own files."""
        log = self.base / 'shell.log'
        return [line for line in log.read_text(errors='replace').splitlines()
                if re.search(r'TypeError|ReferenceError|Binding loop|Cannot assign', line)
                and re.search(r'Services/Files/|Modules/FileChooser/|Portals/FileChooser', line)] if log.exists() else []


class ReliabilityCase(unittest.TestCase):
    def setUp(self):
        require_disk_backed_paths(os.environ.get('TMPDIR', ''))
        directory = TemporaryDirectory(prefix='fcr-', dir=os.environ['TMPDIR'])
        self.addCleanup(directory.cleanup)
        self.chooser = Chooser(Path(directory.name))
        self.addCleanup(self.chooser.stop)
        self.addCleanup(self.keep_logs)
        self.chooser.start_session()

    def keep_logs(self):
        if os.environ.get('FILECHOOSER_EVIDENCE'):
            for log in self.chooser.base.glob('*.log'):
                shutil.copy2(log, Path(os.environ['FILECHOOSER_EVIDENCE']) / f'{self.id().split(".", 1)[1]}.{log.name}')

    def tearDown(self):
        self.assertEqual(self.chooser.script_errors(), [])

    def folder(self, name, *files):
        path = self.chooser.files / name
        path.mkdir(parents=True)
        for file in files:
            (path / file).write_text(f'{file} in {name}\n')
        return str(path)

    def pure(self, library, code):
        """Evaluate against one JavaScript library of the source under test."""
        qml = f'import QtQuick; import "Services/Files/{library}" as Lib; QtObject {{ function run(code) {{ return eval(code); }} }}'
        url = 'Quickshell.shellDir + "/pure.qml"'
        return self.chooser.run(f'(() => {{ var unit = Qt.createQmlObject({json.dumps(qml)}, root, {url}); '
                                f'try {{ return unit.run({json.dumps(code)}); }} finally {{ unit.destroy(); }} }})()')


class Session(ReliabilityCase):
    """What these cases start, they end."""

    def test_stopping_ends_every_process(self):
        self.chooser.start_shell()
        groups = [process.pid for process in self.chooser.processes]
        self.assertTrue(all(map(group_members, groups)))
        self.chooser.stop()
        self.assertEqual([group_members(group) for group in groups], [[], []])


class Memory(ReliabilityCase):
    """Remembered folders and preferences (rows 142 and 148)."""

    def cold_start(self, stored):
        text = stored if isinstance(stored, str) else json.dumps(stored)
        self.chooser.memory_file.write_text(text)
        self.chooser.start_shell()
        return text

    def assert_usable(self, stored, expected_folder):
        """A request works, and neither opening nor canceling rewrites the file."""
        text = self.cold_start(stored)
        self.chooser.wait('FileChooserMemory.ready')
        explicit = self.folder('explicit', 'one.txt')
        self.chooser.open(current_folder=explicit)
        self.chooser.ready()
        self.assertEqual(self.chooser.run('root.request.browser.currentPath'), explicit)
        self.chooser.open()
        self.chooser.ready()
        self.assertEqual(self.chooser.run('root.request.browser.currentPath'), expected_folder or self.chooser.env['HOME'])
        self.chooser.run('root.request.cancel()')
        self.assertEqual(self.chooser.run('root.replies'), [[1, {}]])
        self.assertEqual(self.chooser.memory_file.read_text(), text)

    def test_recent_of_the_wrong_shape_keeps_the_app_folder(self):
        folder = self.folder('kept')
        self.assert_usable({'recent': 5, 'appFolders': {'dev.reliability': folder}}, folder)

    def test_app_folders_of_the_wrong_shape_keep_the_shared_folder(self):
        folder = self.folder('kept')
        self.assert_usable({'appFolders': None, 'sharedFolder': folder, 'preferences': 7, 'recentTimes': 'x'}, folder)

    def test_damaged_file_falls_back_to_home(self):
        self.assert_usable('{"recent": [', None)

    def test_other_root_type_falls_back_to_home(self):
        self.assert_usable([1, 2], None)

    def test_admission_checks_each_field_alone(self):
        self.cold_start({})
        stored = {'recent': ['/a', 7, '/a', 'b', '/c\0', '/d'], 'recentTimes': {'/a': 5, '/d': -1, '/z': 3},
                  'appFolders': {'__proto__': '/p', 'constructor': '/c', 'bad': 'relative'}, 'sharedFolder': ['/x'],
                  'preferences': {'sortKey': 9, 'showHidden': True, 'views': {'mode': 'list', 'columns': 'abc', 'zooms': {'list': 2}}},
                  'later': {'version': 2}}
        data = self.pure('FileChooserMemoryData.js', f'Lib.admit({json.dumps(json.dumps(stored))})')
        self.assertEqual(data['recent'], ['/a', '/d'])
        self.assertEqual(data['recentTimes'], {'/a': 5})
        self.assertEqual(data['appFolders'], {'__proto__': '/p', 'constructor': '/c'})
        self.assertEqual(data['sharedFolder'], '')
        self.assertEqual(data['preferences'], {'view': 'grid', 'sortKey': 'name', 'sortDescending': False,
                                               'showHidden': True, 'views': {'mode': 'list', 'zooms': {'list': 2}}})
        self.assertEqual(data['unknown'], {'later': {'version': 2}})
        self.assertEqual(self.pure('FileChooserMemoryData.js', 'Lib.admit("null").recent'), [])
        self.assertEqual(self.pure('FileChooserMemoryData.js', 'String(Lib.admit("{}").appFolders["constructor"])'), 'undefined')

    def test_remembering_projects_a_new_snapshot(self):
        self.cold_start({})
        result = self.pure('FileChooserMemoryData.js', '''(() => {
          var old = Lib.admit(JSON.stringify({recent: ["/a", "/gone", "/b"], recentTimes: {"/a": 1, "/b": 2},
                                              appFolders: {one: "/a"}, later: 3}));
          var before = Lib.serialize(old);
          var next = Lib.remember(old, ["/a", "/b"], "two", "/b", {view: "list"}, 9);
          return {next: JSON.parse(Lib.serialize(next)), untouched: Lib.serialize(old) === before,
                  asked: Lib.candidates(next)};
        })()''')
        self.assertTrue(result['untouched'])
        self.assertEqual(result['next'], {
            'appFolders': {'one': '/a', 'two': '/b'}, 'sharedFolder': '/b', 'recent': ['/b', '/a'],
            'recentTimes': {'/b': 9, '/a': 1}, 'later': 3,
            'preferences': {'view': 'list', 'sortKey': 'name', 'sortDescending': False, 'showHidden': False}})
        self.assertEqual(result['asked'], ['/b', '/a'])

    def test_validation_reply_is_checked(self):
        self.cold_start({})
        for reply, expected in (({'success': True, 'stdout': '["/b", "/other"]'}, ['/b']),
                                ({'success': False, 'stdout': '["/b"]'}, None),
                                ({'success': True, 'stdout': '{}'}, None), ({'success': True, 'stdout': ''}, None)):
            with self.subTest(reply=reply):
                self.assertEqual(self.pure('FileChooserMemoryData.js',
                                           f'Lib.validated({json.dumps(reply)}, ["/a", "/b"])'), expected)

    def test_late_validation_cannot_replace_a_newer_folder(self):
        older, newer = self.folder('older'), self.folder('newer')
        self.cold_start({'recent': [older], 'appFolders': {'app': older}, 'sharedFolder': older})
        self.chooser.wait('FileChooserMemory.ready')
        self.chooser.hold('remembered')
        self.chooser.run('FileChooserMemory.refresh()')
        self.chooser.held('remembered')
        self.chooser.run(f'FileChooserMemory.remember("app", {json.dumps(newer)}, {{view: "list"}})')
        self.chooser.held('remembered', 2)
        self.chooser.release('remembered')
        self.assertEqual(self.chooser.run('[FileChooserMemory.folderFor("app"), FileChooserMemory.recentLocations, '
                                          'FileChooserMemory.preferences.view]'), [newer, [newer, older], 'list'])

    def test_newest_accepted_state_wins_over_overlapping_writes(self):
        folders = [self.folder(f'choice{index}') for index in range(4)]
        self.cold_start({})
        self.chooser.wait('FileChooserMemory.ready')
        for attempt in range(12):
            final = folders[attempt % len(folders)]
            burst = [[f'app{index % 3}', folders[index % len(folders)], {'view': 'grid'}] for index in range(60)]
            burst.append(['last', final, {'view': 'list'}])
            self.chooser.run(f'root.rememberEach({json.dumps(burst)})')
            self.chooser.wait('root.pendingBurst', 0)
            eventually(self.stored, lambda data: data.get('sharedFolder') == final
                       and data['appFolders'].get('last') == final and data['preferences']['view'] == 'list',
                       f'newest choice {attempt} on disk')
            self.assertEqual(self.chooser.run('FileChooserMemory.folderFor("last")'), final)
        last = self.stored()
        self.chooser.stop_shell()
        self.chooser.start_shell()
        self.chooser.wait('FileChooserMemory.ready')
        self.assertEqual(self.chooser.run('FileChooserMemory.folderFor("last")'), final)
        self.assertEqual(self.stored(), last)

    def stored(self):
        try:
            return json.loads(self.chooser.memory_file.read_text())
        except (OSError, ValueError):
            return {}

    def test_failed_write_keeps_the_choice_for_a_retry(self):
        first = self.folder('first')
        self.chooser.start_shell()
        self.chooser.wait('FileChooserMemory.ready')
        self.chooser.memory_file.mkdir()
        self.chooser.run(f'FileChooserMemory.remember("one", {json.dumps(first)})')
        self.chooser.wait('FileChooserMemory.saveError !== ""')
        self.assertEqual(self.chooser.run('[FileChooserMemory.folderFor("one"), FileChooserMemory.savePending]'), [first, True])
        self.chooser.memory_file.rmdir()
        self.chooser.run('FileChooserMemory.retrySave()')
        self.chooser.wait('FileChooserMemory.savePending', False)
        self.assertEqual(self.chooser.run('FileChooserMemory.saveError'), '')
        self.assertEqual(self.stored()['appFolders'], {'one': first})


if __name__ == '__main__':
    for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(number, end_live_sessions)
    unittest.main(verbosity=2)
