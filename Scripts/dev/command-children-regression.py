#!/usr/bin/env python3
"""Guest-only: a command the shell stops takes everything it started with it.

Covers custom buttons, clipboard watchers and file previews, and native file
operations which outlive their window, not their shell process. External programs
are stand-ins; product files and native mutations are real. Needs guest TMPDIR.
"""
import importlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import unittest

from service_fixture import ROOT, probe, service_fixture, singleton
from filechooser_read_gate import FolderReadGate

buttons = importlib.import_module('custom-button-ipc-regression')

# Says its name once and stays until it is stopped.
WORKER = '#!/bin/sh\necho "$1" >> "$WORK/started"\necho "$1"\nwhile :; do sleep 0.05; done\n'
HELPER = 'Scripts/python/command-group.py'
# Runs the helper, but lets the command's leader end right after the given look at
# the processes, counted from when it is stopped. The leader waits for `release`.
INTERLEAVED = """
import os, runpy, sys
helper, turn = sys.argv[1], int(sys.argv[2])
names = runpy.run_path(helper, run_name='helper')
real, looks = names['retire'].__globals__, 0
leaders = []
def watched(look):
    def wrapper(*words):
        global looks
        result = look(*words)
        if leaders:
            looks += 1
            if looks == turn:
                open(os.environ['WORK'] + '/release', 'w').close()
                os.waitid(os.P_PID, leaders[0], os.WEXITED | os.WNOWAIT)
        return result
    return wrapper
retire = real['retire']
def retired(leader, wake):
    leaders.append(leader)
    retire(leader, wake)
for name in ('ended', 'other_children', 'running_members'):
    real[name] = watched(real[name])
real['retire'] = retired
os._exit(real['main'](sys.argv[3:]))
"""
# Runs the helper while the given process can't be read in the given way.
UNREADABLE = """
import errno, os, runpy, sys
helper, pid, how = sys.argv[1:4]
real = runpy.run_path(helper, run_name='helper')['retire'].__globals__
read = real['read']
def refused(path):
    if path == f'/proc/{pid}/stat':
        if how.startswith('E'):
            raise OSError(getattr(errno, how), how)
        return read('/proc/self/stat')[:{'empty': 0, 'cut short': 12}[how]]
    return read(path)
real['read'] = refused
os._exit(real['main'](sys.argv[4:]))
"""
# Names as the kernel keeps them, in 15 bytes: a character cut in half, and what looks like the end of the name.
ODD_NAMES = ('a' * 14 + '\u00e9', ') Z 1 1 1 (', 'a\nb) R 1 2 3', '\u2028\r\n)')
# Reads one process as each other helper of the shell does.
READERS = {
    'src/images/owned_command.py': 'identity', 'src/images/notification_originals.py': 'identity',
    'src/devmode/overlay.py': 'mount_process_start', 'src/session/helper_session.py': 'proc_identity', 'locker-unit.py': 'proc_identity',
    'plugin-install-store.py': 'process_start'}
READ = """
import importlib, sys
from pathlib import Path
helper = Path(sys.argv[1])
package = helper.parent.parent.name == 'src'
sys.path[:0] = [str(helper.parent), str(helper.parent.parent)]
module = importlib.import_module(f'{helper.parent.name}.{helper.stem}' if package else helper.stem)
assert getattr(module, sys.argv[2])(int(sys.argv[3]))
"""
# As `timeout`, but the limit never comes.
UNLIMITED = '#!/bin/sh\nshift\n"$@"\n'
PLAIN = 'import QtQuick\nItem {}\n'


def processes():
    """The command line of every process that has one: {pid: [argument...]}."""
    found = {}
    for path in Path('/proc').glob('[0-9]*/cmdline'):
        try:
            words = path.read_bytes().split(b'\0')[:-1]
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
        if words:
            found[int(path.parent.name)] = [os.fsdecode(word) for word in words]
    return found


def parent(pid):
    try:
        return int(Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[1])
    except (FileNotFoundError, ProcessLookupError):
        return None


class Commands(unittest.TestCase):
    def setUp(self):
        context = service_fixture('command-children')
        self.fixture = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        self.addCleanup(self.end_workers)
        self.addCleanup(lambda: self.assertNotRegex(self.fixture.output(), r'ReferenceError|TypeError|Cannot assign|Binding loop|is not a type'))
        self.fixture.program('worker', WORKER)
        if (ROOT / HELPER).exists():
            self.fixture.copy(HELPER)

    def workers(self, name=None):
        """The running workers, or those with this name."""
        program = str(self.fixture.bin / 'worker')
        found = [pid for pid, words in processes().items() if words[1:2] == [program] and name in (None, words[2])]
        # A worker that is just starting its `sleep` is there twice: the fork still has its command line.
        return [pid for pid in found if parent(pid) not in (None, *found)]

    def end_workers(self):
        for pid in self.workers():
            os.kill(pid, signal.SIGKILL)

    def started(self, *names):
        self.fixture.wait(lambda: set(names) <= set(self.fixture.lines('started')), f'{names} started')

    def gone(self, *names):
        self.fixture.wait(lambda: not any(map(self.workers, names)), f'{names} ended')


class HelperTest(Commands):
    """command-group.py by itself."""

    def run_group(self, mode, script, helper=(str(ROOT / HELPER),)):
        child = subprocess.Popen([sys.executable, '-ISB', *helper, mode, 'sh', '-c', script], text=True,
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=self.fixture.environment())
        self.addCleanup(child.stdout.close)
        self.addCleanup(child.stdin.close)
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        return child

    def test_every_way_to_stop(self):
        scripts = {'a pipeline': 'worker a | cat', 'a background job': 'worker a & wait',
                   'a job with its own group': 'timeout 1000 worker a | cat',
                   'one that ignores the request': "trap '' TERM; worker a | cat"}
        stops = {'SIGTERM': subprocess.Popen.terminate, 'SIGKILL': subprocess.Popen.kill, 'closed stdin': lambda child: child.stdin.close()}
        for what, script in scripts.items():
            for how, stop in stops.items():
                with self.subTest(script=what, stop=how):
                    self.end_workers()
                    (self.fixture.work / 'started').unlink(missing_ok=True)
                    child = self.run_group('leave', script)
                    self.started('a')
                    stop(child)
                    if how == 'SIGKILL':
                        # As Quickshell does once its child is gone.
                        child.wait(timeout=30)
                        child.stdin.close()
                        self.gone('a')
                    else:
                        # The stop is answered only when everything has ended.
                        self.assertNotEqual(child.wait(timeout=30), 0)
                        self.assertEqual(self.workers('a'), [])

    def test_the_leader_can_end_at_any_moment(self):
        # It starts another job right before it ends. That one has a group of its own, and so
        # has the first in one case. In the other the first is gone at once, and the leader,
        # which waits without a child, is all there is to see.
        for first in ('timeout 1000 worker a', 'worker a'):
            script = (f'trap : TERM; {first} & while [ ! -e "$WORK/release" ]; do :; done\n'
                      'timeout 1000 worker late & while ! grep -q late "$WORK/started"; do sleep 0.02; done')
            for turn in range(1, 14):
                with self.subTest(first=first, turn=turn):
                    self.end_workers()
                    for name in ('started', 'release'):
                        (self.fixture.work / name).unlink(missing_ok=True)
                    child = self.run_group('end', script, helper=('-c', INTERLEAVED, str(ROOT / HELPER), str(turn)))
                    self.started('a')
                    child.terminate()
                    child.wait(timeout=30)
                    self.assertIn('late', self.fixture.lines('started'), 'the leader was not ended at that moment')
                    self.assertEqual(self.workers(), [])

    def test_a_job_that_starts_another_while_it_is_ended(self):
        for what, late in (('ends when asked', 'worker late'), ('has to be killed', "(trap '' TERM; worker late)")):
            with self.subTest(late=what):
                self.end_workers()
                (self.fixture.work / 'started').unlink(missing_ok=True)
                (self.fixture.work / 'job').write_text(
                    f'late() {{ {late} & echo forked >> "$WORK/started"; exit; }}\n'
                    'trap late TERM\nworker a & wait\n')
                child = self.run_group('end', 'timeout 1000 sh "$WORK/job" | cat')
                self.started('a')
                child.terminate()
                child.wait(timeout=30)
                self.assertIn('forked', self.fixture.lines('started'))
                self.assertEqual(self.workers(), [])

    def unrelated(self, name='unrelated'):
        """Another process of this user, with this name, that has nothing to do with the command."""
        path = os.fsencode(self.fixture.work) + b'/' + os.fsencode(name)
        os.symlink('/usr/bin/sleep', path)
        child = subprocess.Popen([path, '300'], start_new_session=True)
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        return child

    def ends_as_usual(self, other, **helper):
        """A command that ends by itself, and one that has to be killed, next to another process."""
        for script, code in (('exit 0', 0), ('exit 5', 5)):
            self.assertEqual(self.run_group('end', script, **helper).wait(timeout=30), code)
        (self.fixture.work / 'started').unlink(missing_ok=True)
        child = self.run_group('end', "trap '' TERM; worker a | cat", **helper)
        self.started('a')
        child.terminate()
        self.assertEqual(child.wait(timeout=30), 128 + signal.SIGTERM)
        self.assertEqual(self.workers('a'), [])
        self.assertIsNone(other.poll(), 'the other process goes on')

    def test_any_name_of_another_process(self):
        for name in ODD_NAMES:
            with self.subTest(name=name):
                self.end_workers()
                other = self.unrelated(name)
                kept = Path(f'/proc/{other.pid}/comm').read_bytes()
                try:
                    self.assertEqual(kept, os.fsencode(name)[:15] + b'\n')
                    self.ends_as_usual(other)
                finally:
                    other.kill()
                    other.wait()

    def test_another_process_that_cannot_be_read(self):
        other = self.unrelated()
        for how in ('EACCES', 'EPERM', 'ESRCH', 'ENOENT', 'EIO', 'empty', 'cut short'):
            with self.subTest(how=how):
                self.end_workers()
                self.ends_as_usual(other, helper=('-c', UNREADABLE, str(ROOT / HELPER), str(other.pid), how))

    def test_other_helpers_read_any_name(self):
        for name in ODD_NAMES:
            other = self.unrelated(name)
            for helper, function in READERS.items():
                with self.subTest(name=name, helper=helper):
                    result = subprocess.run([sys.executable, '-B', '-c', READ, str(ROOT / 'Scripts/python' / helper), function, str(other.pid)],
                                            capture_output=True, text=True, timeout=30)
                    self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_stopped_command_can_clean_up(self):
        child = self.run_group('end', 'trap \'echo cleaned >> "$WORK/cleaned"; exit 3\' TERM; worker a & wait')
        self.started('a')
        child.terminate()
        self.assertEqual(child.wait(timeout=30), 3)
        self.assertEqual(self.fixture.lines('cleaned'), ['cleaned'])

    def test_jobs_of_a_command_that_ended_by_itself(self):
        for mode, job, left in (('leave', 'worker a', 1), ('end', 'worker a', 0), ('end', 'timeout 1000 worker a', 0)):
            with self.subTest(mode=mode, job=job):
                self.end_workers()
                (self.fixture.work / 'started').unlink(missing_ok=True)
                child = self.run_group(mode, f'{job} > /dev/null & while [ ! -e "$WORK/started" ]; do sleep 0.02; done; exit 4')
                self.assertEqual(child.wait(timeout=30), 4)
                self.assertEqual(len(self.workers('a')), left)

    def test_a_job_that_left_the_session_stays(self):
        child = self.run_group('end', 'setsid worker away > /dev/null & worker a')
        self.started('a', 'away')
        child.terminate()
        child.wait(timeout=30)
        self.assertEqual([len(self.workers(name)) for name in ('a', 'away')], [0, 1])

    def test_a_job_ends_whose_parent_left_the_session(self):
        # The job stays in the session, with a group of its own. Its parent goes on elsewhere.
        child = self.run_group('end', '(timeout 1000 worker a > /dev/null & exec setsid worker away > /dev/null) & wait')
        self.started('a', 'away')
        self.assertNotEqual(os.getsid(self.workers('a')[0]), os.getsid(self.workers('away')[0]))
        child.terminate()
        child.wait(timeout=30)
        self.assertEqual([len(self.workers(name)) for name in ('a', 'away')], [0, 1])

    def test_the_command_runs_as_usual(self):
        for script, code, output in (('exit 7', 7, ''), ('kill -9 $$', 137, ''), ('cat; echo end', 0, 'end\n'),
                                     # `yes` has to end by SIGPIPE, which Python ignores.
                                     ('{ { yes; echo $? >&3; } | head -n 1 > /dev/null; } 3>&1', 0, '141\n')):
            with self.subTest(script=script):
                child = self.run_group('end', script)
                self.assertEqual((child.stdout.read(), child.wait(timeout=30)), (output, code))
        missing = subprocess.run([sys.executable, '-ISB', str(ROOT / HELPER), 'end', 'no-such-program-here'],
                                 stdin=subprocess.PIPE, capture_output=True, text=True, timeout=30)
        self.assertEqual((missing.returncode, 'no-such-program-here' in missing.stderr), (127, True))

    def test_ended_orphans_are_reaped(self):
        # Some shells become their last command instead of starting it.
        for last in ('worker a; :', 'exec worker a'):
            with self.subTest(last=last):
                self.end_workers()
                (self.fixture.work / 'started').unlink(missing_ok=True)
                self.run_group('end', '(true &); (true &); ' + last)
                self.started('a')
                leader = os.getsid(self.workers('a')[0])
                owner = parent(leader)
                self.fixture.wait(lambda: Path(f'/proc/{owner}/task/{owner}/children').read_text().split() == [str(leader)],
                                  'no orphans are left')

    def test_finish_ignores_every_stop(self):
        for how in (subprocess.Popen.terminate, subprocess.Popen.kill):
            with self.subTest(how=how.__name__):
                for name in ('started', 'release', 'finished'):
                    (self.fixture.work / name).unlink(missing_ok=True)
                child = self.run_group('finish', 'read word; echo "$word" >> "$WORK/started"\n'
                                       'while [ ! -e "$WORK/release" ]; do sleep 0.02; done; echo "$word" >> "$WORK/finished"')
                child.stdin.write('given\n')
                child.stdin.close()
                self.started('given')
                how(child)
                (self.fixture.work / 'release').touch()
                self.fixture.wait(lambda: self.fixture.lines('finished') == ['given'], 'the command finishes')
                if how is subprocess.Popen.terminate:
                    self.assertEqual(child.wait(timeout=30), 0)


class CustomButtonTest(Commands):
    def show(self, **fields):
        fixture = self.fixture
        fixture.copy(buttons.WIDGET, buttons.SERVICE)
        fixture.write('Commons/Settings.qml', singleton(buttons.SETTINGS % json.dumps(dict(left=[buttons.button(**fields)], center=[], right=[]))))
        fixture.write('Services/UI/BarWidgetRegistry.qml', singleton(buttons.REGISTRY))
        fixture.write('Modules/Bar/Extras/BarPill.qml', buttons.PILL)
        for name in ('Modules/Panels/Settings/Unused.qml', 'Widgets/Unused.qml'):
            fixture.write(name, PLAIN)
        layout = json.loads(fixture.screens.read_text())
        layout['screens'].append(dict(layout['screens'][0], name='TEST-2', x=800))
        fixture.screens.write_text(json.dumps(layout))
        fixture.start(buttons.PROBE)
        fixture.call('load', 0, True)

    def change(self, **fields):
        self.fixture.call('configure', json.dumps([buttons.button(**fields)]))

    def shows(self, text):
        self.fixture.wait(lambda: self.fixture.state()['texts'][0] == text, f'the button shows {text!r}')

    def test_a_changed_stream_replaces_the_old_one(self):
        self.show(textStream=True, textCommand='worker old | cat')
        self.shows('old')
        self.change(textStream=True, textCommand='worker new | cat')
        self.shows('new')
        self.assertEqual(self.workers('old'), [])
        self.assertEqual(len(self.workers('new')), 1)

    def test_an_emptied_stream_ends_and_shows_nothing(self):
        self.show(textStream=True, textCommand='worker old | cat')
        self.shows('old')
        self.change(textStream=True, textCommand='')
        self.shows('')
        self.gone('old')

    def test_a_stream_ends_with_its_button(self):
        self.show(textStream=True, textCommand='worker old > /dev/null & echo up; wait')
        self.shows('up')
        self.fixture.call('load', 0, False)
        self.gone('old')

    def test_a_stream_that_is_switched_off_gives_way_to_the_poll(self):
        self.show(textStream=True, textCommand='worker old | cat')
        self.shows('old')
        self.change(textCommand='echo polled')
        self.shows('polled')
        self.gone('old')

    def test_a_stream_that_ended_starts_again_without_its_old_jobs(self):
        # Each run ends once its own job has started.
        self.show(textStream=True, textCommand='touch "$WORK/started"; before=$(wc -l < "$WORK/started"); worker job > /dev/null &\n'
                  'while [ "$(wc -l < "$WORK/started")" = "$before" ]; do sleep 0.02; done; echo up')
        self.fixture.wait(lambda: len(self.fixture.lines('started')) >= 3, 'the third start')
        self.assertLessEqual(len(self.workers('job')), 1)

    def test_a_poll_that_hangs_gives_way_to_the_changed_command(self):
        self.show(textCommand='worker old | cat')
        self.started('old')
        self.change(textCommand='echo new')
        self.shows('new')
        self.assertEqual(self.workers('old'), [])

    def test_an_emptied_poll_shows_nothing(self):
        self.show(textCommand='echo old')
        self.shows('old')
        self.change(textCommand='')
        self.shows('')

    def test_a_poll_may_start_a_job(self):
        self.show(textCommand='worker job > /dev/null 2>&1 & echo up')
        self.shows('up')
        self.started('job')
        self.assertEqual(len(self.workers('job')), 1)


CLIPBOARD = probe('''
    function set(name: string, value: string): void { Settings.data.appLauncher[name] = value; }
    function enable(on: bool): void { Settings.data.appLauncher.enableClipboardHistory = on; }
''', 'import qs.Commons\nimport qs.Services.Keyboard', '''
  Component.onCompleted: ClipboardService.checkCliphistAvailability()
''')


class ClipboardTest(Commands):
    def setUp(self):
        super().setUp()
        fixture = self.fixture
        fixture.copy('Services/Keyboard/ClipboardService.qml')
        fixture.write('Commons/Settings.qml', singleton('''property QtObject data: QtObject {
  property QtObject appLauncher: QtObject {
    property bool enableClipboardHistory: true
    property string clipboardWatchTextCommand: "worker text-old | cat"
    property string clipboardWatchImageCommand: "worker image-old | cat"
  }
}'''))
        fixture.write('Commons/Time.qml', singleton('readonly property int timestamp: 1000'))
        fixture.write('Services/UI/ToastService.qml', singleton('function showWarning() {}'))
        fixture.write('Scripts/python/src/clipboard/watch-cliphist.py', 'import sys\nsys.stdin.read()\n')
        fixture.program('cliphist', '#!/bin/sh\nexit 0\n')
        fixture.start(CLIPBOARD)
        self.started('text-old', 'image-old')

    def test_a_changed_command_replaces_its_watcher(self):
        for kind, other in (('Text', 'image-old'), ('Image', 'text-new')):
            self.fixture.call('set', f'clipboardWatch{kind}Command', f'worker {kind.lower()}-new | cat')
            self.started(f'{kind.lower()}-new')
            self.assertEqual(self.workers(f'{kind.lower()}-old'), [])
            self.assertEqual(len(self.workers(other)), 1)

    def test_an_emptied_command_watches_nothing(self):
        self.fixture.call('set', 'clipboardWatchTextCommand', '')
        self.gone('text-old')
        self.assertEqual(len(self.workers('image-old')), 1)

    def test_switching_the_history_off_and_on(self):
        self.fixture.call('enable', False)
        self.gone('text-old', 'image-old')
        self.fixture.call('set', 'clipboardWatchTextCommand', 'worker text-new | cat')
        self.fixture.call('enable', True)
        self.fixture.wait(lambda: self.workers('text-new') and self.workers('image-old'), 'both watch again')
        self.assertEqual(self.fixture.lines('started').count('text-old'), 1)

    def test_a_watcher_that_ended_starts_again_with_the_current_command(self):
        self.fixture.call('set', 'clipboardWatchTextCommand', 'echo run >> "$WORK/started"')
        self.fixture.wait(lambda: self.fixture.lines('started').count('run') >= 2, 'the second run')
        self.fixture.call('set', 'clipboardWatchTextCommand', 'worker text-new | cat')
        self.started('text-new')

    def test_the_watchers_end_with_the_shell(self):
        self.fixture.child.kill()
        self.fixture.child.wait(timeout=10)
        self.fixture.child = None
        self.gone('text-old', 'image-old')


# As `timeout`, but hold only the armed Python program and its exact input.
# A recent folder can also occur in a places scan; that is not this check.
STUCK = '''#!/usr/bin/env python3
import json, os, pathlib, sys
def matches(command, target):
    if len(command) != 5 or command[1:3] != ['python3', '-c'] or command[3] != target['code']:
        return False
    value = json.loads(command[4])
    for field in target['field']:
        if not isinstance(value, list) or field >= len(value):
            return False
        value = value[field]
    return value == target['value']
block = pathlib.Path(os.environ['WORK']) / 'block'
try:
    target = json.loads(block.read_text())
except FileNotFoundError:
    target = None
if target:
    if matches(sys.argv[1:], target):
        os.execvp('sh', ['sh', '-c', 'worker check "$1" | cat; exit 124', 'check', target['worker']])
os.execv('/usr/bin/timeout', ['timeout', *sys.argv[1:]])
'''
CHECKS = probe('''
    function start(name: string, argument: string): void { probe.start(name, argument); }
    function checkCode(name: string): string {
      const parts = loader.item;
      return JSON.stringify({"resolver": parts.resolver._resolveCode, "completion": parts.completion._listCode,
                             "prepare": parts.request._nameCode, "accept": parts.request._validateCode,
                             "remember": FileChooserMemory._validateCode}[name]);
    }
    function unload(): void { loader.active = false; }
    function refreshBrowser(): void { loader.item.browser.refresh(); }
    function state(): string { return JSON.stringify(loader.item?.state ?? null); }
''', 'import qs.Commons\nimport qs.Services.Files', '''
  readonly property string folder: Quickshell.env("WORK") + "/files"
  function start(name, argument) {
    const parts = loader.item;
    if (name === "resolver")
      parts.resolver.resolve(argument, "name");
    else if (name === "completion")
      parts.completion.text = argument;
    else if (name === "browser")
      parts.browser.navigate(argument === "/stuck-folder" ? Quickshell.env("WORK") + "/folder-gate/mount/stuck-folder" : folder + argument);
    else if (name === "name")
      parts.request.editSaveName(argument);
    else if (name === "prepare")
      parts.request._prepareName(argument, false);
    else if (name === "accept")
      parts.request.accept();
    else if (name === "remember")
      FileChooserMemory.remember("app", folder + argument, {});
    else if (name === "refresh")
      FileChooserMemory.refresh();
  }
  Loader {
    id: loader
    sourceComponent: Item {
      id: parts
      property alias resolver: resolver
      property alias completion: completion
      property alias browser: browser
      property alias request: request
      property var resolved: []
      property int answered: 0
      readonly property var state: ({
        "resolver": resolved, "completion": completion.suggestions.map(row => row.name), "browser": browser.currentPath,
        "status": browser.status, "saveName": request.saveName, "requestFolder": request.browser.currentPath,
        "requestBusy": request.busy, "replace": request.pendingReplace, "recent": FileChooserMemory.recentLocations, "answered": answered
      })
      FilePathResolver {
        id: resolver
        basePath: probe.folder
        onResolved: result => parts.resolved = result.paths
      }
      FileCompletion { id: completion; basePath: probe.folder; active: true }
      FileBrowser { id: browser }
      FileRequest {
        id: request
        method: "save"
        options: ({"current_name": "plain", "current_folder": Array.from(probe.folder + "/", letter => letter.charCodeAt(0)).concat([0])})
      }
      Connections { target: FileChooserMemory; function onRefreshed() { parts.answered++; } }
    }
  }
''')


class CheckFixtureTest(unittest.TestCase):
    def test_only_the_armed_program_and_input_match(self):
        # Exercise the same named matcher the timeout stand-in runs.
        functions = {}
        exec(compile(STUCK.split('\nblock = ', 1)[0], 'held-check-matcher', 'exec'), functions)
        matches = functions['matches']
        target = {'code': 'memory validation', 'field': [0], 'value': '/files/stuck-folder'}
        command = ['5', 'python3', '-c', target['code'], json.dumps([target['value']])]
        for words, expected in (
                (command, True),
                (command[:3] + ['places scan', command[4]], False),
                (command[:4] + ['[]'], False),
                (command[:4] + ['null'], False),
                (command[:4] + [json.dumps(['/other/stuck-folder'])], False),
                (command[:2] + ['script.py', *command[3:]], False),
                (command + ['another argument'], False)):
            with self.subTest(command=words):
                self.assertEqual(matches(words, target), expected)
        target = {'code': 'selection validation', 'field': [3, 0], 'value': '/files/stuck-file'}
        command = ['5', 'python3', '-c', target['code']]
        self.assertTrue(matches(command + [json.dumps(['save', False, '/files', [target['value']]])], target))
        self.assertFalse(matches(command + [json.dumps(['save', False, '/files', []])], target))


def file_services(fixture):
    """Deploy the chooser services with their complete local helper package."""
    for folder in ('Services/Files', 'Scripts/python/src/filechooser'):
        for path in sorted((ROOT / folder).iterdir()):
            if path.is_file():
                fixture.copy(str(path.relative_to(ROOT)))
    fixture.copy('Scripts/python/file-bookmarks.py', 'Scripts/python/src/path_watch.py')


class FileServicesFixtureTest(unittest.TestCase):
    def test_the_text_reader_keeps_its_local_imports(self):
        with service_fixture('file-services') as fixture:
            file_services(fixture)
            text = fixture.work / 'text'
            text.write_text('fixture text')
            reader = fixture.shell / 'Scripts/python/src/filechooser/preview-text.py'
            result = subprocess.run([sys.executable, '-B', str(reader), str(text)],
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), {'ok': True, 'text': 'fixture text', 'truncated': False})


class ChecksTest(Commands):
    """The short checks of the file chooser: a replaced or abandoned one ends with its children."""

    def setUp(self):
        super().setUp()
        fixture = self.fixture
        file_services(fixture)
        fixture.real_settings()
        # Its real one needs services.
        colors = sorted(set(re.findall(r'AtmoColor\.(\w+)', (ROOT / 'Services/Files/FileTypes.qml').read_text())))
        fixture.write('Commons/AtmoColor.qml', singleton('\n'.join(f'property color {name}: "white"' for name in colors)))
        fixture.program('timeout', STUCK)
        self.files = fixture.work / 'files'
        for name in ('stuck-folder', 'other'):
            (self.files / name).mkdir(parents=True)
        for name in ('first', 'stuck-file'):
            (self.files / name).write_text(name)
        fixture.start(CHECKS)
        self.gate = None
        self.browser_read = None
        self.shows('requestFolder', str(self.files))
        self.fixture.wait(lambda: not self.fixture.state()['requestBusy'], 'the request is ready')

    def shows(self, name, value):
        self.fixture.wait(lambda: self.fixture.state()[name] == value, f'{name} is {value!r}')

    def check_command(self, name, argument):
        """The program and input of the check this case intends to hold."""
        fields = {'resolver': [0], 'completion': [1], 'prepare': [2], 'accept': [3, 0], 'remember': [0]}
        value = argument
        if name in ('resolver', 'remember'):
            value = str(self.files / argument.lstrip('/'))
        elif name == 'accept':
            value = str(self.files / self.fixture.state()['saveName'])
        return {'code': json.loads(self.fixture.call('checkCode', name)), 'field': fields[name],
                'value': value, 'worker': name}

    def held_check(self, name):
        running = processes()
        return {pid for pid in self.workers('check') if running.get(pid, [])[3:4] == [name]}

    def stick(self, name, argument=''):
        """Start a check that gets stuck, and let every later one through."""
        if name == 'browser':
            before = set(self.workers('check'))
            self.hold_browser()
            self.fixture.call('start', name, argument)
            self.gate.held(self.browser_read)
            self.assertEqual(set(self.workers('check')), before, 'native listing started no checking child')
            return
        before = self.held_check(name)
        block = self.fixture.work / 'block'
        staged = block.with_suffix('.new')
        staged.write_text(json.dumps(self.check_command(name, argument)))
        staged.replace(block)
        self.fixture.call('start', name, argument)
        self.fixture.wait(lambda: self.held_check(name) - before, f'{name} is stuck')
        (self.fixture.work / 'block').unlink()

    def replaced(self):
        self.gone('check')
        if self.browser_read is not None:
            self.gate.release(self.browser_read)
            self.browser_read = None

    def hold_browser(self):
        if not self.gate:
            self.gate = FolderReadGate(self.fixture.work / 'folder-gate')
            self.addCleanup(self.stop_gate)
            self.gate.start()
            (self.gate.backing / 'stuck-folder').mkdir()
        self.browser_read = self.gate.hold(self.gate.mount / 'stuck-folder')

    def stop_gate(self):
        self.fixture.stop()
        self.gate.close()

    def test_a_newer_path_ends_the_check_of_the_one_before(self):
        self.stick('resolver', 'stuck-file')
        self.fixture.call('start', 'resolver', 'first')
        self.shows('resolver', [str(self.files / 'first')])
        self.replaced()

    def test_typing_on_ends_the_completion_before(self):
        self.stick('completion', 'stuck')
        self.fixture.call('start', 'completion', 'fir')
        self.shows('completion', ['first'])
        self.replaced()

    def test_another_folder_ends_the_check_of_the_one_before(self):
        self.stick('browser', '/stuck-folder')
        self.fixture.call('start', 'browser', '/other')
        self.shows('browser', str(self.files / 'other'))
        self.shows('status', 'ready')
        self.replaced()

    def test_leaving_a_folder_ends_its_own_check(self):
        # Native Fio has no Python checking process. Hold the actual loaded
        # folder's re-read, then require the replacement to work independently.
        self.hold_browser()
        self.gate.command('release ' + self.browser_read)
        self.fixture.call('start', 'browser', '/stuck-folder')
        self.shows('browser', str(self.gate.mount / 'stuck-folder'))
        self.shows('status', 'ready')
        self.hold_browser()
        self.fixture.call('refreshBrowser')
        self.gate.held(self.browser_read)
        self.fixture.call('start', 'browser', '/other')
        self.shows('browser', str(self.files / 'other'))
        self.shows('status', 'ready')
        self.replaced()

    def test_a_changed_name_ends_the_checks_of_the_one_before(self):
        for check in ('prepare', 'accept'):
            with self.subTest(check=check):
                self.fixture.call('start', 'name', 'stuck-name')
                self.stick(check, 'stuck-name.txt')
                self.fixture.call('start', 'name', 'first')
                self.replaced()
        self.fixture.call('start', 'accept', '')
        self.shows('replace', str(self.files / 'first'))

    def test_newer_memory_ends_the_check_before(self):
        self.stick('remember', '/stuck-folder')
        before = self.fixture.state()['answered']
        self.fixture.call('start', 'refresh', '')
        self.shows('recent', [str(self.files / 'stuck-folder')])
        self.shows('answered', before + 1)
        self.replaced()

    def test_every_check_ends_with_its_window(self):
        for name, argument in (('resolver', 'stuck-file'), ('completion', 'stuck'), ('browser', '/stuck-folder'), ('prepare', 'stuck.txt')):
            self.stick(name, argument)
        # Three external checks and one native read are all genuinely held.
        # Fio's native read has no child process to retire.
        self.assertGreaterEqual(len(self.workers('check')), 3)
        self.assertTrue(self.gate.readers[self.browser_read])
        self.fixture.call('unload')
        self.replaced()
        self.assertIsNone(self.fixture.state())


FILES = probe('''
    function preview(path: string): void {
      probe.manualPreview = true;
      probe.file = path ? {"path": path, "name": path, "kind": "text", "directory": false} : null;
    }
    function load(shown: bool): void { loader.active = shown; }
    function navigate(path: string): void { loader.item.request.browser.navigate(path); }
    function choose(name: string, extend: bool): void {
      const request = loader.item.request;
      request.selection.click(request.browser.indexOfPath(request.browser.currentPath + "/" + name), extend ? Qt.ControlModifier : Qt.NoModifier);
    }
    function renameAndLeave(name: string, path: string): void {
      loader.item.operations.beginRename();
      loader.item.operations.rename(name);
      probe.observe(loader.item.operations);
      navigate(path);
    }
    function requestDelete(): void { loader.item.operations.requestDelete(); }
    function confirmDelete(): void {
      loader.item.operations.confirmDelete();
      probe.observe(loader.item.operations);
    }
    function cancel(): void { loader.item.request.cancel(); }
    function filter(text: string): void { loader.item.request.filterText = text; }
    function state(): string {
      const item = loader.item;
      return JSON.stringify({"ui": item ? item.snapshot() : null, "delivered": probe.delivered,
                             "events": probe.events, "result": probe.result});
    }
''', 'import qs.Commons\nimport qs.Services.Files', '''
  property var file: null
  property bool manualPreview: false
  property int delivered: 0
  property var events: []
  property var result: null
  readonly property string folder: Quickshell.env("WORK") + "/files"
  function record(kind) { events = events.concat([kind]); }
  function observe(operationOwner) {
    const operation = operationOwner._operation;
    if (!operation) throw new Error("no native operation");
    // Independent of the owner's Connections, including after its destruction.
    // Two queued turns let the consumer finish its queued reconciliation first.
    operation.finished.connect(function(value) {
      probe.result = value.status;
      Qt.callLater(function() { Qt.callLater(function() { probe.delivered++; }); });
    });
  }
  Loader {
    id: loader
    sourceComponent: Item {
      id: parts
      property alias request: request
      readonly property var operations: request.browser.operations
      function snapshot() {
        const browser = request.browser, selection = request.selection;
        return {"status": shown.status, "text": shown.text, "preview": shown.path,
                "busy": operations.busy, "error": operations.errorText, "pending": operations.pendingDelete,
                "path": browser.currentPath, "browserStatus": browser.status, "settled": request.settled,
                "listingSettled": browser.listingSettled, "names": names(), "selected": selection.selectedPaths,
                "cursor": browser.entry(selection.cursor)?.path || "", "filter": request.filterText,
                "hidden": browser.showHidden, "saveName": request.saveName, "renaming": operations.renaming,
                "renameError": operations.renameError, "renamePath": operations.renamePath, "renameName": operations.renameName,
                "creating": operations.creatingFolder, "createName": operations.newFolderName, "createError": operations.createFolderError,
                "requestError": request.errorText, "browserError": browser.errorText, "openName": request.openDisplayName,
                "replace": request.pendingReplace, "anchor": selection.snapshot().anchor};
      }
      function names() {
        const browser = request.browser, result = [];
        for (let i = 0; i < browser.count; i++) result.push(browser.entry(i).name);
        return result;
      }
      FileRequest {
        id: request
        method: "open"
        options: ({"multiple": true, "current_folder": Array.from(probe.folder + "/", letter => letter.charCodeAt(0)).concat([0])})
      }
      FilePreview {
        id: shown
        item: {
          if (probe.manualPreview) return probe.file;
          void request.browser.listingRevision;
          const row = request.browser.entry(request.selection.cursor);
          return row ? Object.assign({}, row, {kind: "text"}) : null;
        }
      }
      Connections {
        target: parts.operations
        function onRenameApplied() { probe.record("applied"); }
        function onRenamed() { probe.record("renamed"); }
        function onCompleted() { probe.record("completed"); }
      }
    }
  }
''')


class FilesTest(Commands):
    def setUp(self):
        super().setUp()
        fixture = self.fixture
        file_services(fixture)
        fixture.real_settings()
        colors = sorted(set(re.findall(r'AtmoColor\.(\w+)', (ROOT / 'Services/Files/FileTypes.qml').read_text())))
        fixture.write('Commons/AtmoColor.qml', singleton('\n'.join(f'property color {name}: "white"' for name in colors)))
        self.files = fixture.work / 'files'
        self.files.mkdir()
        for name in ('first', 'second'):
            (self.files / name).write_text(f'{name} text')
        # Nobody writes to it, so opening it waits.
        self.stuck = self.files / 'stuck'
        os.mkfifo(self.stuck)

    def readers(self):
        return [pid for pid, words in processes().items() if words[-1] == str(self.stuck) and 'python' in words[0] and '-ISB' not in words]

    def preview_stuck(self):
        self.addCleanup(lambda: [os.kill(pid, signal.SIGKILL) for pid in self.readers()])
        self.fixture.program('timeout', UNLIMITED)
        self.fixture.start(FILES)
        self.fixture.call('preview', str(self.stuck))
        self.fixture.wait(self.readers, 'the preview is being read')

    def ui(self):
        return self.fixture.state()['ui']

    def ready(self, folder):
        self.fixture.wait(lambda: self.ui() and self.ui()['path'] == str(folder)
                          and self.ui()['browserStatus'] == 'ready' and self.ui()['listingSettled'],
                          f'folder ready: {folder}')

    def native_files(self, nested=False):
        """Mutations run in a subfolder of a real, task-owned writable FUSE mount."""
        self.gate = FolderReadGate(self.fixture.work / 'mutation-gate', mutations=True)
        self.addCleanup(self.stop_gate)
        for name in ('files', 'other', 'staging'):
            (self.gate.backing / name).mkdir()
        for name in ('first', 'second'):
            (self.gate.backing / 'files' / name).write_text(f'{name} text')
        if nested:
            (self.gate.backing / 'files/directory').mkdir()
            (self.gate.backing / 'files/directory/held').write_text('nested text')
        (self.gate.backing / 'other/keep').write_text('other text')
        (self.gate.backing / 'staging/added').write_text('added text')
        self.gate.start()
        self.fixture.start(FILES)
        self.ready(self.files)
        self.files = self.gate.mount / 'files'
        self.fixture.call('navigate', str(self.files))
        self.ready(self.files)
        expected = (['directory'] if nested else []) + ['first', 'second']
        self.fixture.wait(lambda: self.ui()['names'] == expected, 'native file rows have facts')

    def stop_gate(self):
        self.fixture.stop()
        self.gate.close()

    def choose(self, name, extend=False):
        self.fixture.call('choose', name, extend)

    def held_delete(self, batch=False, target='first'):
        self.choose(target)
        if batch:
            self.choose('second', True)
        self.fixture.call('requestDelete')
        expected = [str(self.files / name) for name in ((target, 'second') if batch else (target,))]
        self.fixture.wait(lambda: self.ui()['pending'] == expected, 'fresh stat confirmation')
        # stat is not the mutation: all bytes still exist until confirmation.
        self.assertEqual([(self.files / name).read_text() for name in ('first', 'second')], ['first text', 'second text'])
        key = self.gate.hold_mutation('unlink', self.files / ('directory/held' if target == 'directory' else target))
        self.fixture.call('confirmDelete')
        self.gate.mutation_held(key)
        self.assertTrue(self.ui()['busy'])
        return key

    def delivered(self):
        self.fixture.wait(lambda: self.fixture.state()['delivered'] == 1, 'native result delivered after reconciliation')

    def test_the_next_preview_ends_the_one_before(self):
        self.preview_stuck()
        self.fixture.call('preview', str(self.files / 'first'))
        self.fixture.wait(lambda: self.ui()['text'] == 'first text', 'the next preview')
        self.fixture.wait(lambda: not self.readers(), 'the reader ended')
        self.assertEqual(self.ui()['status'], 'ready')

    def test_a_preview_ends_with_its_window(self):
        self.preview_stuck()
        self.fixture.call('load', False)
        self.fixture.wait(lambda: not self.readers(), 'the reader ended')

    def test_a_change_finishes_when_its_window_goes_away(self):
        self.native_files()
        key = self.held_delete(batch=True)
        self.fixture.call('load', False)
        self.assertIsNone(self.ui())
        self.gate.release_mutation(key)
        self.delivered()
        self.assertFalse((self.files / 'first').exists())
        self.assertFalse((self.files / 'second').exists())
        self.assertEqual(self.fixture.state(), {'ui': None, 'delivered': 1, 'events': [], 'result': 'done'})

    def test_a_change_has_no_time_limit(self):
        self.native_files()
        # Nothing pretends time passed: a native call is really held, and no
        # timeout command owns it. Other chooser checks retain their timeouts.
        self.fixture.call('preview', '')
        self.fixture.program('timeout', '#!/bin/sh\necho "$*" >> "$WORK/timeouts"\nexec /usr/bin/timeout "$@"\n')
        key = self.held_delete(batch=True)
        self.assertEqual(self.fixture.lines('timeouts'), [])
        self.gate.release_mutation(key)
        self.delivered()
        self.fixture.wait(lambda: not self.ui()['busy'], 'native mutation settled')
        self.assertEqual(self.fixture.lines('timeouts'), [])
        self.assertEqual((self.ui()['error'], self.fixture.state()['result']), ('', 'done'))
        self.assertFalse((self.files / 'first').exists())
        self.assertFalse((self.files / 'second').exists())

    def test_looking_at_files_still_answers(self):
        self.fixture.start(FILES)
        self.ready(self.files)
        self.choose('first')
        self.choose('second', True)
        self.fixture.call('requestDelete')
        self.fixture.wait(lambda: self.ui()['pending'] == [str(self.files / name) for name in ('first', 'second')], 'the question')
        self.assertEqual([(self.files / name).read_text() for name in ('first', 'second')], ['first text', 'second text'])

    def test_a_held_delete_does_not_hold_unrelated_listing_or_consumers(self):
        # Hold a nested unlink: the kernel's parent-directory lock is on the
        # selected tree, not the folder the chooser is watching.
        self.native_files(nested=True)
        key = self.held_delete(target='directory')
        self.choose('second')
        self.fixture.wait(lambda: self.ui()['text'] == 'second text', 'selected file preview')
        (self.gate.mount / 'staging/added').rename(self.files / 'added')
        (self.files / 'second').unlink()
        self.fixture.wait(lambda: self.ui()['names'] == ['directory', 'added', 'first'] and self.ui()['selected'] == []
                          and self.ui()['cursor'] == '' and self.ui()['preview'] == '' and self.ui()['text'] == '',
                          'external changes reach listing, selection, cursor and preview while delete held')
        self.assertTrue(self.ui()['busy'])
        self.assertTrue((self.gate.backing / 'files/directory/held').exists())
        self.gate.release_mutation(key)
        self.delivered()
        self.fixture.wait(lambda: self.ui()['names'] == ['added', 'first'] and not self.ui()['busy'], 'delete completes normally')
        self.assertFalse((self.files / 'directory').exists())
        self.assertEqual((self.files / 'first').read_text(), 'first text')
        self.assertEqual((self.files / 'added').read_text(), 'added text')

    def late_delete(self, action):
        """A nested unlink locks its parent, not the folder being revisited."""
        self.native_files(nested=True)
        key = self.held_delete(target='directory')
        if action in ('navigation', 'revisit'):
            self.fixture.call('navigate', str(self.gate.mount / 'other'))
            self.ready(self.gate.mount / 'other')
        if action == 'revisit':
            self.fixture.call('navigate', str(self.files))
            self.ready(self.files)
        elif action == 'cancel':
            self.fixture.call('cancel')
        elif action == 'destruction':
            self.fixture.call('load', False)
            self.assertIsNone(self.ui())
            self.fixture.call('load', True)
            self.ready(self.fixture.work / 'files')
            self.fixture.call('navigate', str(self.files))
            self.ready(self.files)
        name = 'keep' if action == 'navigation' else 'second'
        self.fixture.call('filter', name)
        self.fixture.wait(lambda: self.ui()['names'] == [name] and self.ui()['listingSettled'], 'new filtered rows')
        self.choose(name)
        self.fixture.wait(lambda: self.ui()['text'] == ('other text' if action == 'navigation' else 'second text'),
                          'new intent preview')
        before = self.fixture.state()
        self.gate.release_mutation(key)
        self.delivered()
        self.assertFalse((self.files / 'directory').exists())
        self.assertEqual((self.files / 'first').read_text(), 'first text')
        self.assertEqual((self.files / 'second').read_text(), 'second text')
        after = self.fixture.state()
        self.assertEqual(after['result'], 'done')
        self.assertEqual(after['ui'], before['ui'])
        self.assertEqual(after['events'], before['events'])

    def test_late_delete_after_navigation(self):
        self.late_delete('navigation')

    def test_late_delete_after_revisit(self):
        self.late_delete('revisit')

    def test_late_delete_after_cancel(self):
        self.late_delete('cancel')

    def test_late_delete_after_destruction(self):
        self.late_delete('destruction')

    def test_rename_finishes_after_immediately_leaving(self):
        # Both calls happen in one QML turn. Either the disk rename or the
        # navigation may finish first; neither can leak into the other folder.
        other = self.fixture.work / 'other'
        other.mkdir()
        (other / 'keep').write_text('other text')
        self.fixture.start(FILES)
        self.ready(self.files)
        self.choose('first')
        self.fixture.call('renameAndLeave', '.renamed', str(other))
        self.ready(other)
        self.fixture.call('filter', 'keep')
        self.choose('keep')
        self.fixture.wait(lambda: self.ui()['text'] == 'other text' and self.ui()['listingSettled'],
                          'new folder intent ready')
        before = self.fixture.state()
        self.delivered()
        self.assertFalse((self.files / 'first').exists())
        self.assertEqual((self.files / '.renamed').read_text(), 'first text')
        self.assertEqual((self.files / 'second').read_text(), 'second text')
        after = self.fixture.state()
        self.assertEqual(after['result'], 'done')
        self.assertEqual(after['ui'], before['ui'])
        self.assertEqual(after['events'], before['events'])
        self.assertEqual(after['events'], [])
        self.assertFalse(after['ui']['hidden'])
        self.assertEqual(after['ui']['names'], ['keep'])
        self.assertEqual(after['ui']['error'], '')
        self.assertEqual(after['ui']['renameError'], '')


if __name__ == '__main__':
    unittest.main(verbosity=2)
