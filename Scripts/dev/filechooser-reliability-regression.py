#!/usr/bin/env python3
"""File chooser state that must survive bad input, slow workers and lost outputs.

Guest only. Runs the real chooser services and window in a private headless sway
session with its own bus and profile, so it never touches the guest's desktop:

TMPDIR=<disk workspace>/tmp python3 -B Scripts/dev/filechooser-reliability-regression.py

Needs qs, sway, swaymsg, dbus-run-session, c++, pkg-config, fuse3 headers,
fusermount3, usable /dev/fuse, update-mime-database and, for the output cases, grim.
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
import xml.etree.ElementTree as ET

from fixture_profile import without_shell_overrides
from filechooser_read_gate import FolderReadGate
from workspace_guard import require_disk_backed_paths


ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(os.environ.get('FILECHOOSER_SOURCE', ROOT)).resolve()
FIXTURE = ROOT / 'Scripts/dev/fixtures/filechooser-reliability.qml'
DEADLINE = 20

# The path and memory workers still start through timeout. Folder scans are
# native now: FolderReadGate blocks an actual filesystem read instead.
HOLDER = r'''#!/usr/bin/env bash
case "$*" in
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
        self.gate = None
        self.folder_holds = {}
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
        self.env = dict(without_shell_overrides(), HOME=str(base / 'home'), TMPDIR=str(base / 'tmp'),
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
        if self.gate:
            self.gate.close()
        self.live.discard(self)

    def sway(self, *command):
        run = subprocess.run(['swaymsg', '-r', *command], env=self.env, check=True, capture_output=True, text=True, timeout=DEADLINE)
        return json.loads(run.stdout)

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
        self.wait('root.request.browser.status === "ready" && root.request.browser.listingSettled')

    # Workers -------------------------------------------------------------
    def gated_folder(self, name, *files):
        if not self.gate:
            self.gate = FolderReadGate(self.base / 'folder-gate')
            self.gate.start()
        backing = self.gate.backing / name
        backing.mkdir(parents=True)
        for file in files:
            (backing / file).write_text(f'{file} in {name}\n')
        return str(self.gate.mount / name)

    def hold_folder(self, path):
        self.folder_holds[path] = self.gate.hold(path)

    def held_folder(self, path):
        return self.gate.held(self.folder_holds[path])

    def release_folder(self, path):
        self.gate.release(self.folder_holds.pop(path))
        self.delivery_barrier()

    def delivery_barrier(self):
        for _ in range(2):
            seen = self.run('root.probes')
            self.run('root.startProbe()')
            self.wait('root.probes', seen + 1)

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
        self.delivery_barrier()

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
            if self.chooser.gate:
                for log in self.chooser.gate.base.glob('*.log'):
                    shutil.copy2(log, Path(os.environ['FILECHOOSER_EVIDENCE']) / f'{self.id().split(".", 1)[1]}.gate-{log.name}')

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
        self.chooser.gated_folder('cleanup', 'one.txt')
        gate = self.chooser.gate
        process = gate.process
        self.chooser.start_shell()
        groups = [process.pid for process in self.chooser.processes]
        self.assertTrue(all(map(group_members, groups)))
        self.chooser.stop()
        self.assertEqual([group_members(group) for group in groups], [[], []])
        self.assertIsNotNone(process.poll())
        self.assertFalse(os.path.ismount(gate.mount))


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


class Browser(ReliabilityCase):
    """Navigation, health checks and publication (rows 43, 44, 144 and 145)."""

    def start(self, folder, **options):
        self.chooser.start_shell()
        self.chooser.open(current_folder=folder, **options)
        self.chooser.ready()
        self.chooser.run('root.watch(root.request.browser)')

    def state(self):
        return self.chooser.run('[root.request.browser.status, root.request.browser.currentPath, '
                                'root.names(root.request.browser)]')

    def health_check(self):
        """A live change forces a read of the still-shown healthy folder."""
        folder = self.chooser.run('root.request.browser.currentPath')
        marker = Path(folder, 'health-probe.txt')
        marker.touch()
        self.chooser.wait('root.names(root.request.browser).includes("health-probe.txt")')
        marker.unlink()
        self.chooser.wait('root.names(root.request.browser).includes("health-probe.txt")', False)

    def test_real_folder_gate_contract(self):
        folder = self.chooser.gated_folder('gate', 'one.txt')
        backing = self.chooser.gate.backing / 'gate'
        (backing / 'sub').mkdir()
        (backing / 'link').symlink_to('one.txt')
        # Exercise passthrough facts, access, file reads, links and directory
        # offsets before using the same mount for a held native scan.
        code = '''import json, os, pathlib, sys
p = pathlib.Path(sys.argv[1])
try:
    with (p / "one.txt").open("a") as output:
        output.write("must not be written")
except OSError:
    refused = True
else:
    refused = False
print(json.dumps([sorted(os.listdir(p)), (p / "one.txt").read_text(),
                  os.readlink(p / "link"), os.access(p, os.R_OK | os.X_OK),
                  (p / "sub").is_dir(), refused]))
'''
        result = subprocess.run(['python3', '-c', code, folder], capture_output=True, text=True,
                                check=True, timeout=DEADLINE)
        self.assertEqual(json.loads(result.stdout),
                         [['link', 'one.txt', 'sub'], 'one.txt in gate\n', 'one.txt', True, True, True])
        self.chooser.start_shell()
        self.chooser.hold_folder(folder)
        self.chooser.open(current_folder=folder)
        readers = self.chooser.held_folder(folder)
        self.assertTrue(readers)
        self.assertEqual(self.state(), ['loading', '', []])
        self.chooser.release_folder(folder)
        self.chooser.ready()
        self.assertEqual(self.state(), ['ready', folder, ['sub', 'link', 'one.txt']])

    def test_a_recovered_folder_accepts_operations_again(self):
        folder = self.folder('locked', 'one.txt')
        self.addCleanup(os.chmod, folder, 0o755)
        self.start(folder)
        os.chmod(folder, 0)
        self.chooser.wait('root.request.browser.status', 'error')
        self.assertNotEqual(self.chooser.run('root.request.browser.errorText'), '')
        self.assertFalse(self.chooser.run('root.request.browser.operations.available'))
        os.chmod(folder, 0o755)
        self.chooser.ready()
        self.assertEqual(self.state(), ['ready', folder, ['one.txt']])
        self.assertEqual(self.chooser.run('root.request.browser.errorText'), '')
        self.chooser.run('root.request.browser.createFolder("made")')
        eventually(lambda: Path(folder, 'made').is_dir(), bool, 'the new folder')

    def test_held_checks_still_report_and_recover(self):
        folder = self.chooser.gated_folder('slow', 'one.txt')
        backing = self.chooser.gate.backing / 'slow'
        self.addCleanup(os.chmod, backing, 0o755)
        self.start(folder)
        self.chooser.hold_folder(folder)
        self.chooser.run('root.request.browser.refresh()')
        self.chooser.held_folder(folder)
        os.chmod(backing, 0)
        self.chooser.delivery_barrier()
        self.assertEqual(self.state(), ['ready', folder, ['one.txt']])
        self.chooser.release_folder(folder)
        self.chooser.wait('root.request.browser.status', 'error')
        os.chmod(backing, 0o755)
        self.chooser.run('root.request.browser.refresh()')
        self.chooser.ready()

    def test_a_late_check_of_the_previous_folder_is_ignored(self):
        old, new = self.chooser.gated_folder('old', 'old.txt'), self.folder('new', 'new.txt')
        backing = self.chooser.gate.backing / 'old'
        self.addCleanup(os.chmod, backing, 0o755)
        self.start(old)
        self.chooser.hold_folder(old)
        self.chooser.run('root.request.browser.refresh()')
        self.chooser.held_folder(old)
        os.chmod(backing, 0)
        self.chooser.run(f'root.request.browser.navigate({json.dumps(new)})')
        self.chooser.ready()
        self.chooser.release_folder(old)
        self.chooser.ready()
        self.assertEqual(self.state(), ['ready', new, ['new.txt']])
        self.assertNotIn('error', self.chooser.run('root.statuses'))

    def test_a_previous_folder_disappearing_does_not_replace_a_newer_navigation(self):
        old = self.folder('old', 'old.txt')
        new = self.chooser.gated_folder('new', 'new.txt')
        self.start(old)
        self.chooser.hold_folder(new)
        self.chooser.run(f'root.request.browser.navigate({json.dumps(new)})')
        self.chooser.held_folder(new)
        Path(old, 'old.txt').unlink()
        os.rmdir(old)
        self.chooser.delivery_barrier()
        self.assertEqual(self.chooser.run('root.request.browser.status'), 'loading')
        self.chooser.release_folder(new)
        self.chooser.ready()
        self.assertEqual(self.state(), ['ready', new, ['new.txt']])
        self.assertNotIn('error', self.chooser.run('root.statuses'))

    def test_a_healthy_folder_does_not_hide_a_refused_navigation(self):
        folder = self.folder('here', 'one.txt')
        self.start(folder)
        self.chooser.run(f'root.request.browser.navigate({json.dumps(folder + "/missing")})')
        self.chooser.wait('root.request.browser.status', 'error')
        self.health_check()
        self.assertEqual(self.state(), ['error', folder, ['one.txt']])
        self.assertNotEqual(self.chooser.run('root.request.browser.errorText'), '')

    def retry_while_shown_folder_is_held(self, recover):
        """The prior Error is not an answer to a retry queued behind a read."""
        shown = self.chooser.gated_folder('shown', 'shown.txt')
        target = self.folder('refused', 'target.txt')
        self.addCleanup(os.chmod, target, 0o755)
        self.start(shown)
        # Use the public watch switch to start exactly a read of loadedPath,
        # without resetting the refused requested path or its Error status.
        self.chooser.run('root.request.browser.directory.watch = false')
        os.chmod(target, 0)
        self.chooser.run(f'root.request.browser.navigate({json.dumps(target)})')
        self.chooser.wait('root.request.browser.status === "error" && !root.request.browser._navigation')
        self.assertEqual(self.state(), ['error', shown, ['shown.txt']])
        self.chooser.hold_folder(shown)
        self.chooser.run('root.request.browser.directory.watch = true')
        self.assertTrue(self.chooser.held_folder(shown))
        self.assertEqual(self.chooser.run(
            '[root.request.browser.directory.status, root.request.browser.refreshing]'), [3, True])
        self.assertEqual(self.chooser.run('root.request.browser.listingOutcome'), 'pending')
        if recover:
            os.chmod(target, 0o755)
        self.chooser.run(f'''(() => {{
          var browser = root.request.browser, token;
          root.published = [];
          browser.navigationFinished.connect((navigation, ready) =>
            root.published.push([navigation === token, ready, browser.currentPath, root.names(browser)]));
          token = browser.navigate({json.dumps(target)});
        }})()''')
        self.chooser.delivery_barrier()
        self.assertEqual(self.chooser.run(
            '[root.request.browser.status, root.request.browser._navigation !== null, '
            'root.request.browser.refreshing, root.published]'), ['loading', True, True, []])
        self.assertEqual(self.chooser.run('root.request.browser.listingOutcome'), 'pending')
        self.chooser.release_folder(shown)
        self.chooser.wait('root.request.browser._navigation === null && !root.request.browser.refreshing')
        self.chooser.delivery_barrier()
        final_path, final_rows = (target, ['target.txt']) if recover else (shown, ['shown.txt'])
        self.assertEqual(self.state(), ['ready' if recover else 'error', final_path, final_rows])
        self.assertEqual(self.chooser.run('root.published'), [[True, recover, final_path, final_rows]])
        self.assertEqual(self.chooser.run('root.request.browser.listingOutcome'), 'settled')

    def test_retry_waits_for_the_read_then_publishes_matching_path_and_rows(self):
        self.retry_while_shown_folder_is_held(True)

    def test_retry_waits_for_a_new_refusal_and_keeps_the_shown_rows(self):
        self.retry_while_shown_folder_is_held(False)

    def test_health_recovery_does_not_clear_a_refused_navigation(self):
        folder = self.folder('here', 'one.txt')
        self.addCleanup(os.chmod, folder, 0o755)
        self.start(folder)
        self.chooser.run(f'root.request.browser.navigate({json.dumps(folder + "/missing")})')
        self.chooser.wait('root.request.browser.status', 'error')
        error = self.chooser.run('root.request.browser.errorText')
        os.chmod(folder, 0)
        self.chooser.wait('root.request.browser.directory.stale')
        self.assertEqual(self.chooser.run('root.request.browser.errorText'), error)
        os.chmod(folder, 0o755)
        self.chooser.wait('root.request.browser.directory.stale', False)
        self.health_check()
        self.assertEqual(self.state(), ['error', folder, ['one.txt']])
        self.assertEqual(self.chooser.run('root.request.browser.errorText'), error)

    def test_a_folder_lost_after_its_check_settles_and_keeps_the_old_one(self):
        folder, other = self.folder('here', 'one.txt'), self.folder('other', 'two.txt')
        lost = self.chooser.gated_folder('lost')
        self.start(folder)
        self.chooser.hold_folder(lost)
        self.chooser.run(f'root.request.browser.navigate({json.dumps(lost)})')
        self.chooser.held_folder(lost)
        os.rmdir(self.chooser.gate.backing / 'lost')
        self.chooser.release_folder(lost)
        self.chooser.wait('root.request.browser.status', 'error')
        self.chooser.wait('root.names(root.request.browser)', ['one.txt'])
        self.assertEqual(self.chooser.run('root.request.browser.currentPath'), folder)
        self.chooser.run(f'root.request.browser.navigate({json.dumps(other)})')
        self.chooser.ready()
        self.assertEqual(self.state(), ['ready', other, ['two.txt']])

    def test_a_deleted_folder_moves_to_its_parent(self):
        folder = self.folder('outer/inner')
        self.start(folder)
        os.rmdir(folder)
        self.chooser.wait('root.request.browser.currentPath', str(Path(folder).parent))
        self.chooser.ready()
        self.assertNotEqual(self.chooser.run('root.request.browser.errorText'), '')

    def test_path_rows_and_history_change_together(self):
        first, second = self.folder('per%20cent \u00e9', 'a.txt', 'b.txt'), self.folder('second', 'c.txt')
        self.start(first)
        self.chooser.run("""(() => {
          var browser = root.request.browser;
          root.published = [];
          browser.currentPathChanged.connect(() => root.published.push([browser.currentPath, root.names(browser)]));
        })()""")
        self.chooser.run('root.request.selection.click(1, Qt.NoModifier)')
        for step, path, rows in ((f'navigate({json.dumps(second)})', second, ['c.txt']),
                                 ('back()', first, ['a.txt', 'b.txt']), ('forward()', second, ['c.txt']),
                                 ('back()', first, ['a.txt', 'b.txt'])):
            self.chooser.run(f'root.request.browser.{step}')
            self.chooser.wait('root.request.browser.currentPath', path)
            self.chooser.ready()
            self.assertEqual(self.state(), ['ready', path, rows])
        self.assertEqual(self.chooser.run('root.request.selection.selectedPaths'), [first + '/b.txt'])
        self.assertEqual(self.chooser.run('[root.request.browser.canBack, root.request.browser.canForward]'), [False, True])
        own = {first: ['a.txt', 'b.txt'], second: ['c.txt']}
        for path, rows in self.chooser.run('root.published'):
            self.assertIn(rows, ([], own[path]), 'rows of another folder were published')

    def preview_a_note(self):
        folder = self.folder('replaced', '.first', 'note.txt', 'other.txt', '.zlast')
        self.start(folder)
        self.chooser.run('root.show()')
        self.chooser.wait('!!root.window')
        self.chooser.run('root.request.selection.click(0, Qt.NoModifier)')
        self.chooser.run('root.find(root.window.contentItem, item => typeof item.openFrom === "function")'
                         '.openFrom(Qt.rect(0, 0, 10, 10))')
        self.chooser.wait('root.window.preview.text', 'note.txt in replaced\n')
        return Path(folder, 'note.txt'), self.chooser.run('root.request.browser.count')

    def test_a_replaced_file_updates_its_open_preview(self):
        note, count = self.preview_a_note()
        replacement = self.chooser.base / 'replacement'
        replacement.write_text('the replacement text\n')
        os.replace(replacement, note)
        self.chooser.wait('root.window.preview.text', 'the replacement text\n')
        self.assertEqual(self.chooser.run('root.request.browser.count'), count)

    def test_another_file_keeps_the_selection_and_its_preview(self):
        note, count = self.preview_a_note()
        self.chooser.run('root.window.preview.statusChanged.connect(() => root.statuses.push(root.window.preview.status))')
        self.chooser.run('root.statuses = []')
        Path(note.parent, 'unrelated.txt').write_text('new\n')
        self.chooser.wait('root.request.browser.count', count + 1)
        self.assertEqual(self.chooser.run('root.statuses'), [], 'another file reloaded the preview')
        self.assertEqual(self.chooser.run('root.request.selection.selectedPaths'), [str(note)])
        note.unlink()
        self.chooser.wait('root.request.browser.count', count)
        self.assertEqual(self.chooser.run('[root.request.selection.selectedPaths, root.window.preview.status]'), [[], 'idle'])

    def test_decisions(self):
        self.chooser.start_shell()

        def state(code):
            return self.pure('FileBrowserState.js', code)

        # There is no JSON listing protocol now. Admission errors are Fio
        # codes, but every old health-policy branch remains asserted.
        for code, expected in (('not-a-folder', 'not-folder'), ('missing', 'missing'), ('permission', 'permission'),
                               ('link-loop', 'link-loop'), ('name-too-long', 'name-too-long'),
                               ('unknown', 'unavailable'), ('', 'unavailable')):
            self.assertEqual(state(f'Lib.folderReason({json.dumps(code)})'), expected)
        for code, nearest, broken, expected in (('', '', False, 'none'), ('', '', True, 'recover'),
                                                ('missing', '/', False, 'leave'), ('missing', '/a', True, 'report'),
                                                ('permission', '/', True, 'report')):
            self.assertEqual(state(f'Lib.healthAction({json.dumps(code)}, {json.dumps(nearest)}, "/a", {json.dumps(broken)})'), expected)
        history = state("""(() => {
          var go = (current, path, index) => Lib.publish(current, {path: path, historyIndex: index});
          var a = go(null, "/a", -1).publication;
          var remembered = Lib.rememberState(a, "viewport", 3);
          var b = go(remembered, "/b", -1).publication;
          var back = go(b, "/a", 0);
          var again = go(back.publication, "/a", -1).publication;
          var c = go(back.publication, "/c", -1).publication;
          return [a.history[0].state, back.restore, again.history.length, again.index, c.history.map(entry => entry.path), c.index];
        })()""")
        self.assertEqual(history, [{}, {'viewport': 3}, 2, 0, ['/a', '/c'], 1])
        self.assertEqual(state("""(() => {
          var row = {path: "/a", directory: false, size: 1, modified: new Date(5)};
          var same = Object.assign({}, row, {modified: new Date(5)}), touched = Object.assign({}, row, {modified: new Date(6)});
          return [Lib.sameEntry(row, same), Lib.sameEntry(row, touched), Lib.sameEntry(row, null), Lib.sameEntry(null, null)];
        })()"""), [True, False, False, True])


class Input(ReliabilityCase):
    """The newest input wins over anything older still in progress (row 45)."""

    def start(self, method='open', held_folder=False, **options):
        self.here = self.folder('here', 'mine.txt', 'other.txt')
        self.there = (self.chooser.gated_folder if held_folder else self.folder)('there', 'dropped.txt')
        self.dropped = self.there + '/dropped.txt'
        self.chooser.start_shell()
        self.chooser.open(method, current_folder=self.here, **options)
        self.chooser.ready()

    def drop(self, path):
        self.assertTrue(self.chooser.run(f'root.request.locateDrop([root.uri({json.dumps(path)})])'))

    def select(self, path):
        self.chooser.run(f'root.request.selection.click(root.request.browser.indexOfPath({json.dumps(path)}), Qt.NoModifier)')

    def accepted(self):
        self.chooser.run('root.request.accept()')
        self.chooser.wait('root.replies.length', 1)
        response, results = self.chooser.run('root.replies[0]')
        self.assertEqual(response, 0)
        return results['uris']

    def assert_untouched_by_the_drop(self):
        self.assertEqual(self.chooser.run('[root.request.browser.currentPath, root.request.browser.status, '
                                          'root.request.errorText]'), [self.here, 'ready', ''])

    def test_a_newer_save_name_survives_an_older_drop(self):
        self.start('save', current_name='draft.txt')
        self.chooser.hold('path')
        self.drop(self.dropped)
        self.chooser.held('path')
        self.chooser.run('root.request.editSaveName("newer.txt")')
        self.chooser.release('path')
        self.assert_untouched_by_the_drop()
        self.assertEqual(self.accepted(), [Path(self.here, 'newer.txt').as_uri()])

    def test_the_same_save_name_entered_again_is_newer_input(self):
        self.start('save', current_name='draft.txt')
        self.chooser.hold('path')
        self.drop(self.dropped)
        self.chooser.held('path')
        self.chooser.run('root.request.editSaveName("draft.txt")')
        self.chooser.release('path')
        self.assert_untouched_by_the_drop()

    def test_a_newer_open_name_survives_an_older_drop(self):
        self.start()
        self.chooser.hold('path')
        self.drop(self.dropped)
        self.chooser.held('path')
        self.chooser.run('root.request.editOpenName("mine.txt")')
        self.chooser.release('path')
        self.assert_untouched_by_the_drop()
        self.assertEqual(self.accepted(), [Path(self.here, 'mine.txt').as_uri()])

    def test_a_newer_selection_survives_an_older_drop(self):
        self.start()
        self.chooser.hold('path')
        self.drop(self.dropped)
        self.chooser.held('path')
        self.select(self.here + '/other.txt')
        self.chooser.release('path')
        self.assert_untouched_by_the_drop()
        self.assertEqual(self.accepted(), [Path(self.here, 'other.txt').as_uri()])

    def test_the_newer_of_two_drops_wins(self):
        self.start()
        second = self.folder('second', 'second.txt') + '/second.txt'
        self.chooser.hold('path')
        self.drop(self.dropped)
        self.drop(second)
        self.chooser.held('path', 2)
        self.chooser.release('path')
        self.chooser.wait('root.request.selection.selectedPaths', [second])
        self.chooser.ready()
        self.assertEqual(self.accepted(), [Path(second).as_uri()])

    def test_an_older_drop_cannot_report_its_failure(self):
        self.start()
        self.chooser.hold('path')
        self.drop(self.here + '/missing/../file.txt')
        self.chooser.held('path')
        self.chooser.run('root.request.editOpenName("mine.txt")')
        self.chooser.release('path')
        self.assert_untouched_by_the_drop()

    def test_a_name_edited_while_the_dropped_folder_loads_is_kept(self):
        self.start('save', held_folder=True, current_name='draft.txt')
        self.chooser.hold_folder(self.there)
        self.drop(self.dropped)
        self.chooser.held_folder(self.there)
        self.chooser.run('root.request.editSaveName("newer.txt")')
        self.chooser.release_folder(self.there)
        self.chooser.wait('root.request.browser.currentPath', self.there)
        self.chooser.ready()
        self.assertEqual(self.chooser.run('[root.request.saveName, root.request.selection.selectedPaths]'), ['newer.txt', []])

    def test_a_drop_locates_and_never_accepts(self):
        name = 'line\nbreak "quoted" 50%.txt'
        self.start()
        target = Path(self.there, name)
        target.write_text('fixture\n')
        self.drop(str(target))
        self.chooser.wait('root.request.selection.selectedPaths', [str(target)])
        self.chooser.ready()
        self.assertEqual(self.chooser.run('root.replies'), [])
        self.assertEqual(self.accepted(), self.chooser.run(f'[root.uri({json.dumps(str(target))})]'))

    def test_a_typed_save_path_still_navigates_and_accepts(self):
        self.start('save', current_name='draft.txt')
        self.chooser.run(f'root.request.submitPath({json.dumps(self.there + "/typed.txt")}, "name")')
        self.chooser.wait('root.replies.length', 1)
        self.assertEqual(self.chooser.run('root.replies[0][1].uris'), [Path(self.there, 'typed.txt').as_uri()])

    def test_a_typed_save_path_replaced_before_it_loads_does_not_accept(self):
        self.start('save', held_folder=True, current_name='draft.txt')
        self.chooser.hold_folder(self.there)
        self.chooser.run(f'root.request.submitPath({json.dumps(self.there + "/typed.txt")}, "name")')
        self.chooser.held_folder(self.there)
        self.chooser.run('root.request.editSaveName("newer.txt")')
        self.chooser.release_folder(self.there)
        self.chooser.wait('root.request.browser.currentPath', self.there)
        self.chooser.ready()
        self.assertEqual(self.chooser.run('[root.request.saveName, root.replies]'), ['newer.txt', []])

    def test_the_current_file_is_selected(self):
        self.start('save')
        self.chooser.open('save', current_file=self.dropped)
        self.chooser.wait('root.request.selection.selectedPaths', [self.dropped])
        self.assertEqual(self.chooser.run('root.request.saveName'), 'dropped.txt')

    def test_the_remembered_folder_does_not_replace_a_newer_navigation(self):
        self.start()
        self.chooser.hold('remembered')
        self.chooser.open()
        self.chooser.held('remembered')
        self.chooser.run(f'root.request.browser.navigate({json.dumps(self.there)})')
        self.chooser.wait('root.request.browser.currentPath', self.there)
        self.chooser.release('remembered')
        self.chooser.ready()
        self.assertEqual(self.chooser.run('root.request.browser.currentPath'), self.there)

    def test_the_remembered_folder_does_not_cancel_a_newer_drop(self):
        self.start()
        self.chooser.hold('remembered')
        self.chooser.hold('path')
        self.chooser.open()
        self.chooser.held('remembered')
        self.drop(self.dropped)
        self.chooser.held('path')
        self.chooser.release('remembered')
        self.chooser.wait('root.request.browser.currentPath', self.chooser.env['HOME'])
        self.chooser.release('path')
        self.chooser.wait('root.request.selection.selectedPaths', [self.dropped])

    def test_a_canceled_request_ignores_a_late_drop(self):
        self.start()
        self.chooser.hold('path')
        self.drop(self.here + '/missing/../file.txt')
        self.chooser.held('path')
        self.chooser.run('root.request.cancel()')
        self.chooser.release('path')
        self.assertEqual(self.chooser.run('[root.request.errorText, root.replies]'), ['', [[1, {}]]])


class Outputs(ReliabilityCase):
    """A request outlives the output it was shown on (row 147)."""

    def start(self, *handles):
        self.here = self.folder('here', 'one.txt')
        self.chooser.sway('create_output')
        self.chooser.start_shell()
        self.chooser.wait('Quickshell.screens.length', 2)
        for handle in handles:
            self.call(handle)

    def call(self, handle):
        self.chooser.run(f'root.call({json.dumps(handle)}, "save", {json.dumps(self.here)}, "draft.txt")')
        self.chooser.wait(f'FileChooserPortal.activeRequests[{json.dumps(handle)}].request.browser.status', 'ready')

    def shown(self):
        """Outputs that draw anything over the plain desktop of this private
        session, where a chooser is the only window there can be."""
        return sorted(output['name'] for output in self.chooser.sway('-t', 'get_outputs') if self.draws(output['name']))

    def draws(self, output):
        capture = subprocess.run(['grim', '-t', 'ppm', '-o', output, '-'], env=self.chooser.env, capture_output=True, timeout=DEADLINE)
        pixels = capture.stdout.split(b'\n', 3)[-1]
        return capture.returncode == 0 and pixels != pixels[:3] * (len(pixels) // 3)

    def wait_shown(self, *names):
        eventually(self.shown, lambda found: found == sorted(names), f'choosers on {names}')

    def test_a_request_moves_with_its_input_and_replies_once(self):
        self.start('/reliability/one', '/reliability/two')
        one = 'FileChooserPortal.activeRequests["/reliability/one"].request'
        first = self.chooser.run('FileChooserPortal.activeRequests["/reliability/one"].output.name')
        self.wait_shown(first)
        self.chooser.run(f'{one}.editSaveName("edited.txt")')
        self.chooser.sway('output', first, 'unplug')
        self.chooser.wait('Quickshell.screens.length', 1)
        second = self.chooser.run('Quickshell.screens[0].name')
        self.assertNotEqual(first, second)
        self.wait_shown(second)
        self.assertEqual(self.chooser.run('Object.values(FileChooserPortal.activeRequests).map(entry => entry.output.name)'),
                         [second, second])
        self.assertEqual(self.chooser.run(f'[{one}.saveName, {one}.browser.currentPath, root.portalReplies]'),
                         ['edited.txt', self.here, []])
        self.chooser.run(f'{one}.accept()')
        self.chooser.wait('root.portalReplies', [['/reliability/one', 0]])
        self.wait_shown(second)
        self.chooser.run('FileChooserPortal.activeRequests["/reliability/two"].request.cancel()')
        self.assertEqual(self.chooser.run('[root.portalReplies, Object.keys(FileChooserPortal.activeRequests)]'),
                         [[['/reliability/one', 0], ['/reliability/two', 1]], []])
        self.wait_shown()

    def test_another_output_leaving_changes_nothing(self):
        self.start('/reliability/one')
        first = self.chooser.run('FileChooserPortal.activeRequests["/reliability/one"].output.name')
        other = next(name for name in self.chooser.run('Array.from(Quickshell.screens).map(screen => screen.name)') if name != first)
        self.chooser.sway('output', other, 'unplug')
        self.chooser.wait('Quickshell.screens.length', 1)
        self.wait_shown(first)
        self.assertEqual(self.chooser.run('root.portalReplies'), [])

    def test_losing_every_output_cancels_once(self):
        self.start('/reliability/one')
        for name in self.chooser.run('Array.from(Quickshell.screens).map(screen => screen.name)'):
            self.chooser.sway('output', name, 'unplug')
        self.chooser.wait('root.portalReplies', [['/reliability/one', 1]])
        self.assertEqual(self.chooser.run('Object.keys(FileChooserPortal.activeRequests)'), [])
        self.assertFalse(self.chooser.memory_file.exists())
        self.chooser.sway('create_output')
        self.chooser.wait('Array.from(Quickshell.screens).filter(screen => screen.name).length', 1)
        self.call('/reliability/one')
        self.assertEqual(self.chooser.run('root.portalReplies'), [['/reliability/one', 1]])

    def test_an_old_request_cannot_settle_a_reused_handle(self):
        self.start('/reliability/one')
        self.chooser.run('root.request = null, root.statuses = [FileChooserPortal.activeRequests["/reliability/one"]], null')
        self.chooser.run('root.statuses[0].request.cancel(), root.call("/reliability/one", "save", '
                         f'{json.dumps(self.here)}, "again.txt"), FileChooserPortal.finish(root.statuses[0], 1, {{}}), null')
        self.assertEqual(self.chooser.run('[root.portalReplies, Object.keys(FileChooserPortal.activeRequests)]'),
                         [[['/reliability/one', 1]], ['/reliability/one']])

    def test_choosing_an_output(self):
        self.start()
        self.assertEqual(self.pure('../../Portals/FileChooserPresentation.js', """(() => {
          var a = {name: "a"}, b = {name: "b"}, placeholder = {name: ""}, gone = {name: "gone"};
          var name = screen => screen ? screen.name : null;
          return [[a, b], [a, b], [a, b], [a, b], [a, b], [placeholder], [], [a, b], [a, b], [a]].map((screens, index) => name(Lib.outputFor(screens,
            [null, null, b, gone, gone, gone, a, a, a, a][index],
            [null, b, a, gone, b, null, null, null, null, null][index],
            [[], [], [], [], [], [], [], [a], [a, a], [a, a]][index])));
        })()"""), ['a', 'b', 'b', 'a', 'b', None, None, 'a', 'b', None])


def pdf_with_page_size(width, height):
    """A one-page document. The page is blank; only its size matters here."""
    objects = ['<< /Type /Catalog /Pages 2 0 R >>', '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
               f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] >>']
    text, offsets = '%PDF-1.4\n', []
    for number, body in enumerate(objects, 1):
        offsets.append(len(text))
        text += f'{number} 0 obj\n{body}\nendobj\n'
    table = ''.join(f'{offset:010d} 00000 n \n' for offset in offsets)
    return (text + f'xref\n0 {len(objects) + 1}\n0000000000 65535 f \n{table}'
            f'trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{len(text)}\n%%EOF\n')


class Pdf(ReliabilityCase):
    """A page that cannot be drawn shows the file information (row 153)."""

    def test_states(self):
        self.chooser.start_shell()
        states = {'documentReady': 'R', 'documentError': 'E', 'pageReady': 'r', 'pageError': 'e'}
        for document, page, expected in (('R', 'r', 'ready'), ('R', 'e', 'error'), ('R', 'loading', 'loading'),
                                         ('E', 'r', 'error'), ('E', 'loading', 'error'), ('loading', 'e', 'loading'),
                                         ('loading', 'r', 'loading'), ('null', 'null', 'loading')):
            with self.subTest(document=document, page=page):
                self.assertEqual(self.pure('../../Modules/FileChooser/Optional/PdfPreviewState.js',
                                           f'Lib.previewState({document!r}, {page!r}, {json.dumps(states)})'), expected)

    def test_a_failed_page_reaches_the_information_view(self):
        """The renderer and Quick Look are real; only the page image is replaced,
        by one that takes its status from a file name the case chooses."""
        renderer = self.chooser.tree / 'Modules/FileChooser/Optional/PdfQuickLook.qml'
        text = renderer.read_text()
        self.assertEqual(text.count('PdfPageImage {'), 1)
        renderer.write_text(text.replace('PdfPageImage {', 'FixturePage {').replace('  property url source\n', """  property url source
  component FixturePage: Item {
    property var document
    property int currentFrame
    property int fillMode
    property bool asynchronous
    readonly property real paintedWidth: width
    readonly property real paintedHeight: height
    readonly property int status: String(document.source).includes("broken") ? Image.Error : Image.Ready
  }
"""))
        folder = self.folder('documents')
        for name in ('broken.pdf', 'good.pdf'):
            Path(folder, name).write_text(pdf_with_page_size(200, 100))
        self.chooser.start_shell()
        self.chooser.open(current_folder=folder)
        self.chooser.ready()
        self.chooser.run('root.show()')
        self.chooser.wait('!!root.window && root.window.preview.pdfDetectionDone')
        self.assertTrue(self.chooser.run('root.window.preview.pdfAvailable'), 'this case needs QtPdf in the guest')
        self.chooser.run('root.request.selection.click(0, Qt.NoModifier)')
        self.chooser.run('root.find(root.window.contentItem, item => typeof item.openFrom === "function")'
                         '.openFrom(Qt.rect(0, 0, 10, 10))')
        self.chooser.wait('root.window.previewRenderer.previewState', 'info')
        self.chooser.run('root.request.selection.click(1, Qt.NoModifier)')
        # Also shows that the information view came from the page, not from a
        # renderer that could not load.
        self.chooser.wait('root.window.previewRenderer.previewState', 'ready')


class Mime(ReliabilityCase):
    """Type filters use the installation's own data folders (rows 141 and 143)."""

    def data_folder(self, name, globs, aliases='', subclasses=''):
        folder = self.chooser.base / name
        mime = folder / 'mime'
        (mime / 'packages').mkdir(parents=True, exist_ok=True)
        package = ET.Element('mime-info', xmlns='http://www.freedesktop.org/standards/shared-mime-info')
        types = {}
        for line in globs.splitlines():
            fields = line.split(':')
            if len(fields) not in (3, 4) or not fields[0].isdigit():
                continue
            weight, kind, pattern = fields[:3]
            if kind not in types:
                types[kind] = ET.SubElement(package, 'mime-type', type=kind)
            attributes = {'pattern': pattern, 'weight': weight}
            if len(fields) == 4 and fields[3] == 'cs':
                attributes['case-sensitive'] = 'true'
            ET.SubElement(types[kind], 'glob', attributes)
        for table, tag in ((aliases, 'alias'), (subclasses, 'sub-class-of')):
            for line in table.splitlines():
                pair = line.split()
                if len(pair) != 2:
                    continue
                kind, related = (pair[1], pair[0]) if tag == 'alias' else pair
                if kind not in types:
                    types[kind] = ET.SubElement(package, 'mime-type', type=kind)
                ET.SubElement(types[kind], tag, type=related)
        ET.ElementTree(package).write(mime / 'packages/chooser-test.xml', encoding='utf-8', xml_declaration=True)
        compiled = subprocess.run(['update-mime-database', str(mime)], capture_output=True, text=True,
                                  check=True, timeout=DEADLINE)
        (self.chooser.base / (name + '-mime.log')).write_text(compiled.stdout + compiled.stderr)
        self.assertTrue((mime / 'mime.cache').is_file())
        # Qt reads the real package/cache. Keep the original tables too, so
        # FileTypes still exercises exact precedence and malformed-line inputs.
        for table, text in (('globs2', globs), ('aliases', aliases), ('subclasses', subclasses)):
            (mime / table).write_text(text)
        return folder

    def start(self, *folders):
        """The shell itself still needs the system data folders, so the types
        used here exist nowhere else."""
        system = os.environ.get('XDG_DATA_DIRS') or '/usr/local/share:/usr/share'
        self.chooser.env['XDG_DATA_DIRS'] = ':'.join([*map(str, folders), system])
        self.chooser.start_shell()

    def matches(self, name, mime):
        return self.chooser.run(f'FileTypes.matchesFilter({json.dumps(name)}, ["", [[1, {json.dumps(mime)}]]])')

    def wait_match(self, name, mime):
        self.chooser.wait(f'FileTypes.matchesFilter({json.dumps(name)}, ["", [[1, {json.dumps(mime)}]]])')

    def test_filters_and_suffixes_come_from_every_data_folder(self):
        first = self.data_folder('first %41 data', '50:x-test/one:*.tone\n', 'x-test/old x-test/one\n')
        second = self.data_folder('second', '# comment\n50:x-test/one:*.tonetwo\n50:x-test/child:*.tchild\nbroken\n',
                                  'x-test/old x-test/other\n', 'x-test/child x-test/one\n')
        self.start(first, second)
        self.wait_match('a.tone', 'x-test/old')
        for name, mime, expected in (('a.tonetwo', 'x-test/one', True), ('a.tchild', 'x-test/one', True),
                                     ('a.tone', 'x-test/child', False), ('a.png', 'image/png', True)):
            self.assertEqual(self.matches(name, mime), expected, (name, mime))
        folder = self.folder('typed', 'a.tone', 'b.txt', 'line\nbreak.tone')
        filters = [['Test', [[1, 'x-test/one']]]]
        self.chooser.open('save', current_folder=folder, current_name='report', filters=filters)
        self.chooser.ready()
        self.assertEqual(sorted(self.chooser.run('root.names(root.request.browser)')), ['a.tone', 'line\nbreak.tone'])
        self.chooser.run('root.request.accept()')
        self.chooser.wait('root.replies.length', 1)
        self.assertEqual(self.chooser.run('root.replies[0][1].uris'), [Path(folder, 'report.tone').as_uri()])

    def test_a_type_change_waits_for_the_data(self):
        first = self.data_folder('first', '50:x-test/one:*.tone\n50:x-test/two:*.ttwo\n')
        self.start(first)
        self.wait_match('a.tone', 'x-test/one')
        folder = self.folder('typed')
        filters = [['One', [[1, 'x-test/one']]], ['Two', [[1, 'x-test/two']]]]
        self.chooser.open('save', current_folder=folder, current_name='report.tone', filters=filters)
        self.chooser.ready()
        # One expression: no file can be read before the filter changes.
        self.chooser.run('FileTypes.loadMime(), root.request.currentFilter = root.request.options.filters[1], null')
        self.chooser.wait('root.request.saveName', 'report.ttwo')
        self.chooser.run('FileTypes.loadMime(), root.request.currentFilter = root.request.options.filters[0], '
                         'root.request.editSaveName("typed.ttwo"), null')
        self.chooser.wait('FileTypes.mimeLoading', False)
        self.assertEqual(self.chooser.run('root.request.saveName'), 'typed.ttwo')

    def test_wildcards_cover_line_breaks(self):
        self.start()
        names = ['line\nbreak.txt', 'carriage\rreturn.txt', 'separator\u2028.txt', 'paragraph\u2029.txt']
        folder = self.folder('names', *names, 'line\nbreak.png')
        self.chooser.open(current_folder=folder, filters=[['Text', [[0, '*.txt']]]])
        self.chooser.ready()
        self.assertEqual(sorted(self.chooser.run('root.names(root.request.browser)')), sorted(names))
        for name, pattern, sensitive, expected in (
                ('a\nb', 'a?b', True, True), ('a.txt\n', '*.txt', True, False), ('\na.txt', 'a.txt', True, False),
                ('a\nb', 'a[!x]b', True, True), ('photo1.png', 'photo[0-9].png', True, True), ('A.TXT', '*.txt', True, False),
                ('A.TXT', '*.txt', False, True), ('a+b(c).txt', 'a+b(c).*', True, True), ('aXtxt', 'a.txt', True, False),
                ('a', '[z-a]', True, False)):
            with self.subTest(name=name, pattern=pattern):
                self.assertEqual(self.pure('FileMimeData.js', f'Lib.matchesGlob({json.dumps(name)}, {json.dumps(pattern)}, '
                                                              f'{json.dumps(sensitive)})'), expected)

    def test_merging_data_folders(self):
        self.start()
        roots = [{'globs2': '50:x/a:*.a\n50:x/a:__NOGLOBS__\n50:x/c:*.C:cs\nbad\n', 'aliases': 'constructor x/a\nx/old x/a\n'},
                 {'globs2': '50:x/a:*.lower\n50:x/b:*.b\n50:x/c:*.C:cs\n', 'aliases': 'x/old x/b\n', 'subclasses': 'x/b x/a\nx/b x/a\n'},
                 {'subclasses': 'x/b x/z\n'}]
        merged = self.pure('FileMimeData.js', f'Lib.merge({json.dumps(roots)})')
        self.assertEqual(merged, {
            'globs': [{'mime': 'x/a', 'pattern': '*.a', 'sensitive': False}, {'mime': 'x/c', 'pattern': '*.C', 'sensitive': True},
                      {'mime': 'x/b', 'pattern': '*.b', 'sensitive': False}],
            'aliases': {'constructor': 'x/a', 'x/old': 'x/a'}, 'parents': {'x/b': ['x/a', 'x/z']}})
        self.assertEqual(self.pure('FileMimeData.js', 'Lib.merge([])'), {'globs': [], 'aliases': {}, 'parents': {}})


if __name__ == '__main__':
    for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(number, end_live_sessions)
    unittest.main(verbosity=2)
