#!/usr/bin/env python3
"""Exercise niri snippet discovery and live inotify delivery in the guest."""
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import unittest


NIRI = Path(__file__).resolve().parents[1] / 'python/src/niri'
sys.path.insert(0, str(NIRI))


class Snippets(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix='niri-snippets-')
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)
        self.config = self.work / 'user'
        self.high = self.work / 'high'
        self.low = self.work / 'low'
        self.data = f'{self.high}:{self.low}'

    def test_directory_precedence_and_defaults(self):
        from snippets import snippet_directories

        self.assertEqual(snippet_directories(self.config, self.data), [
            (self.low / 'atmosphera/niri.d', 'system'),
            (self.high / 'atmosphera/niri.d', 'system'),
            (self.config / 'atmosphera/niri.d', 'user'),
        ])
        self.assertEqual(snippet_directories(self.config, '')[:2], [
            (Path('/usr/share/atmosphera/niri.d'), 'system'),
            (Path('/usr/local/share/atmosphera/niri.d'), 'system'),
        ])

    def test_metadata_is_read_only_from_the_leading_comments(self):
        from snippets import parse_snippet_metadata

        self.assertEqual(parse_snippet_metadata(
            '\n  // NAME: Luch picker blur\n// other text\n\n'
            '// dEsCrIpTiOn: Blur live windows behind Luch picker\n'
            'prefer-no-csd\n// name: Too late\n', 'luch-picker.kdl'),
            ('Luch picker blur', 'Blur live windows behind Luch picker'))
        self.assertEqual(parse_snippet_metadata('// name: \n', 'a.kdl'), ('a', ''))

    def test_discovery_merges_sorted_regular_files(self):
        from snippets import discover_snippets

        low, high, user = [base / 'atmosphera/niri.d' for base in (self.low, self.high, self.config)]
        for folder in (low, high, user):
            folder.mkdir(parents=True)
            (folder / 'z.kdl').write_text(f'// name: {folder}\n')
        for folder in (low, high):
            (folder / 'system.kdl').write_text(f'// name: {folder}\n')
        (user / '.hidden.kdl').touch()
        (user / 'ignored.txt').touch()
        (user / 'folder.kdl').mkdir()
        (user / 'broken-link.kdl').symlink_to(self.work / 'absent')
        (user / 'a.kdl').symlink_to(high / 'system.kdl')
        self.assertEqual(discover_snippets(self.config, self.data), [
            dict(id='a.kdl', name=str(high), description='', path=str(user / 'a.kdl'),
                 source='user', overridesSystem=False),
            dict(id='system.kdl', name=str(high), description='', path=str(high / 'system.kdl'),
                 source='system', overridesSystem=False),
            dict(id='z.kdl', name=str(user), description='', path=str(user / 'z.kdl'),
                 source='user', overridesSystem=True),
        ])

    def test_resolution_skips_missing_and_rejects_non_basenames(self):
        from snippets import resolve_enabled_snippets

        a, b = {'id': 'a.kdl'}, {'id': 'b.kdl'}
        self.assertEqual(resolve_enabled_snippets(['b.kdl', 'missing.kdl', 'a.kdl', 'b.kdl'], [b, a]),
                         {'active': [a, b], 'missing': ['missing.kdl']})
        for invalid in ('a', '.hidden.kdl', '../a.kdl', '/a.kdl', 'sub/a.kdl', 1):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                resolve_enabled_snippets([invalid], [])

    def test_watcher_follows_creation_replacement_and_symlink_edits(self):
        command = [sys.executable, '-Bu', str(NIRI / 'watch-snippets.py')]
        target = self.config / 'atmosphera/niri.d'
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              env=os.environ | {'XDG_CONFIG_HOME': str(self.config), 'XDG_DATA_DIRS': self.data}) as process:
            try:
                self.assertEqual(self.read_event(process), 'ready')
                target.mkdir(parents=True)
                file = target / 'new.kdl'
                file.touch()
                self.assertEqual(self.read_event(process), 'changed')
                file.unlink()
                referent = self.work / 'actual.kdl'
                referent.touch()
                file.symlink_to(referent)
                self.assertEqual(self.read_event(process), 'changed')
                referent.write_text('// name: Changed\n')
                self.assertEqual(self.read_event(process), 'changed')
                target.rename(target.with_name('moved'))
                self.assertEqual(self.read_event(process), 'changed')
                process.stdin.close()
                self.assertEqual(process.wait(timeout=5), 0)
            finally:
                if process.poll() is None:
                    process.kill()

    def start_watcher(self, command):
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   env=os.environ | {'XDG_CONFIG_HOME': str(self.config), 'XDG_DATA_DIRS': self.data})
        self.addCleanup(self.stop_watcher, process)
        self.assertEqual(self.read_event(process), 'ready')
        return process

    def stop_watcher(self, process):
        if process.poll() is None:
            process.kill()
        process.communicate()

    def test_watcher_follows_the_targets_of_dangling_links(self):
        folder = self.config / 'atmosphera/niri.d'
        folder.mkdir(parents=True)
        referent = self.work / 'elsewhere/later/actual.kdl'
        (folder / 'linked.kdl').symlink_to(referent)
        (folder / 'loop.kdl').symlink_to('loop.kdl')
        process = self.start_watcher([sys.executable, '-Bu', str(NIRI / 'watch-snippets.py')])
        referent.parent.mkdir(parents=True)
        self.assertEqual(self.read_event(process), 'changed')
        self.settle(process)
        referent.write_text('// name: Created later\n')
        self.assertEqual(self.read_event(process), 'changed')
        from snippets import discover_snippets
        self.assertEqual([entry['name'] for entry in discover_snippets(self.config, self.data)], ['Created later'])
        self.settle(process)
        referent.write_text('// name: Edited later\n')
        self.assertEqual(self.read_event(process), 'changed')

    def test_links_that_cannot_be_followed_do_not_stop_the_watcher(self):
        folder = self.config / 'atmosphera/niri.d'
        folder.mkdir(parents=True)
        (folder / 'recursive.kdl').symlink_to('recursive.kdl/child.kdl')
        (folder / 'long.kdl').symlink_to('n' * 300 + '/child.kdl')
        process = self.start_watcher([sys.executable, '-Bu', str(NIRI / 'watch-snippets.py')])
        (folder / 'ordinary.kdl').touch()
        self.assertEqual(self.read_event(process), 'changed')
        self.settle(process)
        (folder / 'recursive.kdl').unlink()
        self.assertEqual(self.read_event(process), 'changed')

    def test_watcher_covers_a_file_created_while_it_was_installing(self):
        folder = self.config / 'atmosphera/niri.d'
        folder.mkdir(parents=True)
        created = folder / 'raced.kdl'
        # Create the file after the first listing and before the first watch.
        driver = """
import importlib.util, pathlib, sys
helper, created = sys.argv[1:]
sys.path.insert(0, str(pathlib.Path(helper).parent))
spec = importlib.util.spec_from_file_location('watch_snippets', helper)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
real = module.replace_watches
def replace_watches(*args):
    pathlib.Path(created).touch()
    module.replace_watches = real
    return real(*args)
module.replace_watches = replace_watches
module.watch()
"""
        process = self.start_watcher([sys.executable, '-Bu', '-c', driver, str(NIRI / 'watch-snippets.py'), str(created)])
        self.assertTrue(created.exists())
        with created.open('w') as stream:
            stream.write('// name: Edited in place\n')
        self.assertEqual(self.read_event(process), 'changed')

    def settle(self, process):
        """Drain events of one edit; a write can straddle the debounce."""
        while select.select([process.stdout], [], [], 0.5)[0]:
            self.read_event(process)

    def read_event(self, process):
        self.assertTrue(select.select([process.stdout], [], [], 5)[0], 'missing inotify event')
        line = process.stdout.readline()
        self.assertTrue(line, f'watcher exited: {process.poll()}')
        return json.loads(line)['event']


if __name__ == '__main__':
    unittest.main(verbosity=2)
