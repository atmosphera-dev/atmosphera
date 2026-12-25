#!/usr/bin/env python3
"""ShellState on its real file: what is written, by whom, and what a failed write keeps. VM only."""
import json
import re
import unittest

from service_fixture import ROOT, probe, service_fixture, singleton

STATE = 'Commons/ShellState.qml'
SAVED = {'launcherUsage': {'app:editor': 7}, 'changelogState': {'lastSeenVersion': 'v0.15.6'}, 'display': {'eDP-1': {'scale': 1}}}
PROBE = probe('''
    function display(scale: real): void { ShellState.setDisplay({"eDP-1": {"scale": scale}}); }
    function used(key: string): void { ShellState.recordLauncherUsage(key); }
    // A write is on its way when the second use is counted.
    function usedDuringAWrite(key: string): void {
      ShellState.recordLauncherUsage(key);
      ShellState.performSave();
      ShellState.recordLauncherUsage(key);
    }
    function property(name: string, value: string): void {
      ShellState.data[name] = value;
      ShellState.save();
    }
    function save(): void { ShellState.performSave(); }
    function state(): string {
      return JSON.stringify({"loaded": ShellState.isLoaded, "queued": ShellState.saveQueued, "saving": ShellState._saving !== null,
                             "display": ShellState.getDisplay(), "usage": ShellState.data.launcherUsage});
    }
''', 'import qs.Commons')


class ShellState(unittest.TestCase):
    def started(self, locker=False, saved=SAVED, change=lambda source: source, prepare=lambda file: None):
        context = service_fixture('shell-state')
        self.fixture = fixture = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        cache = fixture.work / 'cache'
        cache.mkdir()
        self.file = cache / 'shell-state.json'
        if saved is not None:
            self.file.write_text(saved if isinstance(saved, str) else json.dumps(saved))
        prepare(self.file)
        for path in (ROOT / 'Commons').glob('Confirmed*.qml'):
            fixture.copy(f'Commons/{path.name}')
        fixture.write(STATE, change((ROOT / STATE).read_text()))
        fixture.write('Commons/Settings.qml', singleton(f'''property string cacheDir: "{cache}/"
property bool readOnly: {str(locker).lower()}
property QtObject data: QtObject {{}}'''))
        fixture.start(PROBE)
        fixture.wait(lambda: fixture.state()['loaded'], 'state read')

    def on_disk(self):
        try:
            return json.loads(self.file.read_text())
        except (OSError, ValueError):
            return {}

    def test_the_shell_saves_a_change_and_keeps_the_rest(self):
        self.started()
        self.fixture.call('display', 2)
        self.fixture.wait(lambda: self.on_disk().get('display') == {'eDP-1': {'scale': 2}}, 'display saved')
        self.assertEqual(self.on_disk()['launcherUsage'], SAVED['launcherUsage'])
        self.assertEqual(self.on_disk()['changelogState'], SAVED['changelogState'])

    def test_the_first_save_creates_the_file(self):
        self.started(saved=None)
        self.fixture.call('used', 'app:editor')
        self.fixture.wait(lambda: self.on_disk().get('launcherUsage') == {'app:editor': 1}, 'use saved')

    def test_every_declared_property_is_saved(self):
        added = 'property var addedLater: ""\n\n      // Launcher app usage counts'
        self.started(change=lambda source: source.replace('// Launcher app usage counts', added))
        self.fixture.call('property', 'addedLater', 'kept')
        self.fixture.wait(lambda: self.on_disk().get('addedLater') == 'kept', 'the new property saved')
        adapter = (ROOT / STATE).read_text().split('JsonAdapter {')[1].split('onLoaded')[0]
        self.assertEqual(set(self.on_disk()), set(re.findall(r'property \w+ (\w+)', adapter)) | {'addedLater'})

    def left_alone(self, content):
        """The state is used but the file is not touched, whatever asks for a save."""
        self.fixture.call('used', 'app:editor')
        self.fixture.call('save')
        state = self.fixture.state()
        self.assertEqual(state['usage'], {'app:editor': 1})
        self.assertFalse(state['saving'], 'a write has started')
        self.assertIn('stays as it is', self.fixture.output())
        self.assertEqual(self.file.read_bytes(), content)

    def test_a_file_without_permission_is_not_replaced(self):
        self.started(prepare=lambda file: file.chmod(0))
        self.addCleanup(self.file.chmod, 0o600)
        self.fixture.call('used', 'app:editor')
        self.fixture.call('save')
        self.assertFalse(self.fixture.state()['saving'], 'a write has started')
        self.file.chmod(0o600)
        self.fixture.call('save')
        self.assertFalse(self.fixture.state()['saving'], 'a write has started')
        self.assertIn('stays as it is', self.fixture.output())
        self.assertEqual(self.on_disk(), SAVED)

    def test_a_damaged_file_is_not_replaced(self):
        damaged = json.dumps(SAVED)[:-20]
        self.started(saved=damaged)
        self.left_alone(damaged.encode())

    def test_an_empty_file_is_written(self):
        self.started(saved='')
        self.fixture.call('used', 'app:editor')
        self.fixture.wait(lambda: self.on_disk().get('launcherUsage') == {'app:editor': 1}, 'use saved')

    def test_the_lock_screen_never_writes(self):
        self.started(locker=True)
        self.fixture.call('display', 2)
        state = self.fixture.state()
        self.assertEqual(state['display'], {'eDP-1': {'scale': 2}}, 'the lock screen itself uses the new scale')
        self.assertFalse(state['queued'], 'a write was asked for')
        self.assertEqual(self.on_disk(), SAVED)

    def blocked(self):
        """A directory in place of the file refuses every write."""
        self.file.unlink()
        self.file.mkdir()

    def test_a_failed_write_is_made_up_for_by_the_same_value(self):
        self.started()
        self.blocked()
        self.fixture.call('display', 2)
        self.fixture.wait(lambda: 'Failed to write state file' in self.fixture.output(), 'failed write')
        self.file.rmdir()
        self.fixture.call('display', 2)
        self.fixture.wait(lambda: self.on_disk().get('display') == {'eDP-1': {'scale': 2}}, 'the same value saved')
        self.assertEqual(self.on_disk()['launcherUsage'], SAVED['launcherUsage'])

    def test_a_failed_write_is_tried_again_by_itself(self):
        self.started(change=lambda source: source.replace('interval: 30 * 1000', 'interval: 100'))
        self.blocked()
        self.fixture.call('display', 2)
        self.fixture.wait(lambda: 'Failed to write state file' in self.fixture.output(), 'failed write')
        self.file.rmdir()
        self.fixture.wait(lambda: self.on_disk().get('display') == {'eDP-1': {'scale': 2}}, 'saved without another change')

    def test_a_change_during_a_write_is_kept(self):
        self.started()
        self.fixture.call('usedDuringAWrite', 'app:editor')
        self.fixture.wait(lambda: self.on_disk().get('launcherUsage') == {'app:editor': 9}, 'both uses saved')
        self.assertEqual(self.fixture.state()['usage'], {'app:editor': 9})


if __name__ == '__main__':
    unittest.main(verbosity=2)
