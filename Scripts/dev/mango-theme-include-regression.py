#!/usr/bin/env python3
"""The mango theme hook recognizes its own include and leaves others alone.

Uses private home directories; run in the assigned VM with a disk-backed TMPDIR.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from workspace_guard import require_disk_backed_paths

HOOK = Path(__file__).resolve().parents[2] / 'Scripts/bash/template-apply.sh'
INCLUDE = 'source = ~/.config/mango/noctalia.conf'


class MangoInclude(unittest.TestCase):
    def setUp(self):
        require_disk_backed_paths(os.environ.get('TMPDIR', ''))
        folder = tempfile.TemporaryDirectory(prefix='mango-include-')
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name) / 'home'
        self.mango = self.home / '.config/mango'
        self.mango.mkdir(parents=True)
        (self.mango / 'noctalia.conf').write_text('bordercolor=0x112233ff\n')
        stub = Path(folder.name) / 'bin/mmsg'
        stub.parent.mkdir()
        stub.write_text('#!/bin/sh\necho "$@" >> "$HOME/reloads"\n')
        stub.chmod(0o755)
        self.env = dict(os.environ, HOME=str(self.home), PATH=f'{stub.parent}:{os.environ["PATH"]}')

    def apply(self, main=None, **others):
        """Run the hook and return config.conf afterwards."""
        for name, text in dict(others, config=main).items():
            if text is not None:
                (self.mango / f'{name}.conf').write_text(text)
        subprocess.run(['timeout', '10', 'bash', str(HOOK), 'mango'], env=self.env, check=True, capture_output=True, timeout=15)
        self.assertEqual((self.home / 'reloads').read_text().splitlines()[-1], '-s -d reload_config')
        return (self.mango / 'config.conf').read_text()

    def test_existing_include_is_recognized_in_every_form(self):
        for path in ('~/.config/mango/noctalia.conf', f'{self.mango}/noctalia.conf', './noctalia.conf', 'noctalia.conf'):
            for line in (f'source={path}', f'  source =  {path}  ', f'source-optional = {path}'):
                config = f'borderpx=2\nbordercolor=0xffffffff\n{line}'
                with self.subTest(line=line):
                    self.assertEqual(self.apply(config), config)

    def test_unrelated_home_include_gets_the_theme_and_keeps_its_colors(self):
        config = 'source = ~/.config/mango/binds.conf\nbordercolor=0xffffffff\n'
        for other in (config, config.replace('~', str(self.home)), config + '# ' + INCLUDE + '\n',
                      config + 'source = ~/.config/mango/noctalia.conf.old\n'):
            with self.subTest(config=other):
                result = self.apply(other, binds='focuscolor=0x00ff00ff\n')
                self.assertTrue(result.startswith(other))
                self.assertEqual([line for line in result[len(other):].splitlines() if line and line[0] != '#'], [INCLUDE])
                self.assertEqual((self.mango / 'binds.conf').read_text(), 'focuscolor=0x00ff00ff\n')
                self.assertFalse((self.mango / 'theme.conf.bak').exists())
                self.assertEqual(self.apply(), result)

    def test_first_setup_still_moves_old_colors_to_the_backup(self):
        result = self.apply('borderpx=2\nbordercolor=0xffffffff\n', look='rootcolor=0x000000ff\ngappih=4\n')
        self.assertIn('borderpx=2\n', result)
        self.assertNotIn('bordercolor', result)
        self.assertEqual(result.count(INCLUDE), 1)
        self.assertEqual((self.mango / 'look.conf').read_text(), 'gappih=4\n')
        self.assertEqual(sorted((self.mango / 'theme.conf.bak').read_text().split()), ['bordercolor=0xffffffff', 'rootcolor=0x000000ff'])
        self.assertEqual(self.apply(), result)

    def test_missing_config_is_created(self):
        self.assertEqual(self.apply().count(INCLUDE), 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
