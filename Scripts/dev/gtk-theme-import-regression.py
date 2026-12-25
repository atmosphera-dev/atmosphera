#!/usr/bin/env python3
"""GTK theming: the file the templates write is the one gtk.css imports.

For a test guest only. TMPDIR must be on disk. Runs the real template processor
and GTK hook in a private HOME; no GTK application or desktop setting is touched.
"""

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import resource
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from workspace_guard import require_disk_backed_paths


ROOT = Path(__file__).resolve().parents[2]
THEMING = ROOT / 'Scripts/python/src/theming'
SPEC = importlib.util.spec_from_file_location('gtk_refresh', THEMING / 'gtk-refresh.py')
gtk_refresh = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gtk_refresh)

IMPORT = '@import url("atmosphera.css");'
OLD_IMPORT = '@import url("noctalia.css");'


def registry_outputs():
    """Read the GTK destinations and templates the shell passes to its generator."""
    registry = (ROOT / 'Services/Theming/TemplateRegistry.qml').read_text()
    block = registry[registry.index('"id": "gtk"'):registry.index('"id": "qt"')]
    return re.findall(r'"path": "~/([^"]+)",\s*"input": "([^"]+)"', block)


class GtkThemeImport(unittest.TestCase):
    def setUp(self):
        require_disk_backed_paths(os.environ.get('TMPDIR', ''))
        temporary = TemporaryDirectory(dir=os.environ['TMPDIR'])
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        self.folder = self.home / '.config/gtk-4.0'
        self.folder.mkdir(parents=True)
        self.css = self.folder / 'gtk.css'
        self.colors = self.folder / 'atmosphera.css'
        self.colors.write_text('/* generated */\n')

    def ensure(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return gtk_refresh.ensure_gtk_css_import(self.css, self.colors, 'GTK4')

    def assert_result(self, before, after):
        """Check one refresh, and that the next one leaves the file alone."""
        self.css.write_bytes(before.encode())
        self.assertTrue(self.ensure())
        self.assertEqual(self.css.read_bytes().decode(), after)
        stamp = self.css.stat().st_mtime_ns
        self.assertTrue(self.ensure())
        self.assertEqual(self.css.read_bytes().decode(), after)
        self.assertEqual(self.css.stat().st_mtime_ns, stamp)

    def test_gtk_css_imports_the_files_the_templates_wrote(self):
        self.colors.unlink()
        outputs = registry_outputs()
        self.assertEqual(len(outputs), 2)
        lines = ['[config]']
        for index, (path, template) in enumerate(outputs):
            lines += [f'[templates.gtk_{index}]',
                      f'input_path = {json.dumps(str(ROOT / "Assets/Templates" / template))}',
                      f'output_path = {json.dumps(str(self.home / path))}']
        config = self.home / 'theme.toml'
        config.write_text('\n'.join(lines) + '\n')
        # No gsettings or dconf on this PATH, so the hook changes only the CSS.
        env = dict(os.environ, HOME=str(self.home), PATH=str(self.home / 'no-programs'), PYTHONDONTWRITEBYTECODE='1')
        env.pop('XDG_CONFIG_HOME', None)
        for command in (['template-processor.py', '--scheme', str(ROOT / 'Assets/ColorScheme/MacOS/MacOS.json'), '--config', str(config)],
                        ['gtk-refresh.py', 'dark']):
            run = subprocess.run([sys.executable, str(THEMING / command[0]), *command[1:]], env=env,
                                 capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        for path, _ in outputs:
            written = self.home / path
            targets = re.findall(r'@import url\("([^"]+)"\);', (written.parent / 'gtk.css').read_text())
            self.assertEqual([written.parent / target for target in targets], [written])
            self.assertIn('@define-color accent_color #', written.read_text())

    def test_existing_import_is_left_alone(self):
        for statement in (IMPORT, "@import 'atmosphera.css';", '@import url(atmosphera.css) ;',
                          '@import /* colors */ "./atmosphera.css";',
                          '@IMPORT URL("atmosphera.css");', '@import Url(atmosphera.css);',
                          f'@import url("{self.colors}");', f'@import url("{self.colors.as_uri()}");'):
            with self.subTest(statement=statement):
                css = f'window {{ color: red; }}\n{statement}\nbutton {{ color: blue; }}'
                self.assert_result(css, css)

    def test_text_that_only_looks_like_the_import(self):
        for css in ('@import url("mine.css");\n/* atmosphera.css goes here */\n',
                    f'/* {IMPORT} */\n',
                    '@import url("my-atmosphera.css");\n',
                    '@import url("themes/atmosphera.css");\n',
                    f'@media print {{ {IMPORT} }}\n',
                    '@import url("atmosphera.css") print;\n',
                    'label { font-family: "@import atmosphera.css;"; }\n'):
            with self.subTest(css=css):
                self.assert_result(css, css + '\n' + IMPORT + '\n')

    def test_user_css_is_kept_byte_for_byte(self):
        self.assert_result('', IMPORT + '\n')
        self.assert_result('label { color: red; }', 'label { color: red; }\n\n' + IMPORT + '\n')
        self.assert_result('label { }  \n\n\n', 'label { }  \n\n\n\n' + IMPORT + '\n')
        self.assert_result('label { }\r\n', 'label { }\r\n\r\n' + IMPORT + '\r\n')
        latin = b'/* caf\xe9 */\n'
        self.css.write_bytes(latin)
        self.assertTrue(self.ensure())
        self.assertEqual(self.css.read_bytes(), latin + b'\n' + IMPORT.encode() + b'\n')

    def test_old_import_becomes_the_new_one(self):
        self.assert_result(f'{OLD_IMPORT}\nlabel {{ }}\n', f'{IMPORT}\nlabel {{ }}\n')
        self.assert_result(f'\ufeff{OLD_IMPORT}\n', f'\ufeff{IMPORT}\n')
        self.assert_result('@import URL("noctalia.css");\n', f'{IMPORT}\n')
        self.assert_result(f"a {{ }}\n@import 'noctalia.css';\nb {{ }}\n", f'a {{ }}\n{IMPORT}\nb {{ }}\n')

    def test_old_import_does_not_stay_beside_the_new_one(self):
        self.assert_result(f'{OLD_IMPORT}\nlabel {{ }}\n{IMPORT}\n', f'label {{ }}\n{IMPORT}\n')
        self.assert_result(f'{IMPORT}\n{OLD_IMPORT}', f'{IMPORT}\n')
        self.assert_result(f'{OLD_IMPORT}\na {{ }}\n{OLD_IMPORT}\n', f'a {{ }}\n{IMPORT}\n')
        self.assert_result(f'{IMPORT} {OLD_IMPORT}\na {{ }}\n', f'{IMPORT} \na {{ }}\n')

    def test_other_uses_of_the_old_name_stay(self):
        css = f'/* {OLD_IMPORT} */\n@import url("backup/noctalia.css");\n{IMPORT}\n'
        self.assert_result(css, css)

    def test_unfinished_css_is_reported_and_not_changed(self):
        for css in ('/* open', 'label { color: red;', 'label { content: "open; }\n', '@import url("mine.css")'):
            with self.subTest(css=css):
                self.css.write_text(css)
                self.assertFalse(self.ensure())
                self.assertEqual(self.css.read_text(), css)

    def test_linked_css_is_edited_where_it_lives(self):
        source = self.home / 'dotfiles.css'
        source.write_text(f'{OLD_IMPORT}\n')
        self.css.symlink_to(source)
        self.assertTrue(self.ensure())
        self.assertTrue(self.css.is_symlink())
        self.assertEqual(source.read_text(), f'{IMPORT}\n')

    def test_linked_css_that_is_read_only_becomes_a_local_file(self):
        source = self.home / 'store.css'
        source.write_text(f'{OLD_IMPORT}\nlabel {{ }}\n')
        source.chmod(0o444)
        self.css.symlink_to(source)
        self.assertTrue(self.ensure())
        self.assertFalse(self.css.is_symlink())
        self.assertEqual(self.css.read_text(), f'{IMPORT}\nlabel {{ }}\n')
        self.assertEqual(stat.S_IMODE(self.css.stat().st_mode), 0o644)
        self.assertEqual(source.read_text(), f'{OLD_IMPORT}\nlabel {{ }}\n')

    def test_protected_css_is_left_alone(self):
        self.css.write_text(f'{OLD_IMPORT}\n')
        self.css.chmod(0o444)
        self.assertFalse(self.ensure())
        self.assertEqual(self.css.read_text(), f'{OLD_IMPORT}\n')
        self.assertEqual(stat.S_IMODE(self.css.stat().st_mode), 0o444)

    def test_permissions_are_kept(self):
        self.css.write_text(f'{OLD_IMPORT}\n')
        self.css.chmod(0o640)
        self.assertTrue(self.ensure())
        self.assertEqual(stat.S_IMODE(self.css.stat().st_mode), 0o640)

    def refresh_with_a_full_disk(self):
        """Run the hook where no file may grow past 16 bytes."""
        env = dict(os.environ, HOME=str(self.home), PATH=str(self.home / 'no-programs'), PYTHONDONTWRITEBYTECODE='1')
        env.pop('XDG_CONFIG_HOME', None)
        return subprocess.run([sys.executable, str(THEMING / 'gtk-refresh.py'), 'dark'], env=env, timeout=60,
                              capture_output=True, text=True,
                              preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (16, 16)))

    def test_failed_write_keeps_the_users_css(self):
        css = f'{OLD_IMPORT}\nlabel {{ color: red; }}\n'
        source = self.home / 'store.css'
        source.write_text(css)
        for name, prepare in (('file', lambda: self.css.write_text(css)),
                              ('link', lambda: self.css.symlink_to(source)),
                              ('read-only link', lambda: (source.chmod(0o444), self.css.symlink_to(source)))):
            with self.subTest(name=name):
                self.css.unlink(missing_ok=True)
                prepare()
                run = self.refresh_with_a_full_disk()
                self.assertNotEqual(run.returncode, 0)
                self.assertEqual(self.css.read_text(), css)
                self.assertEqual(self.css.is_symlink(), name != 'file')
                self.assertEqual({path.name for path in self.folder.iterdir()}, {'atmosphera.css', 'gtk.css'})
                self.assertIn('GTK4 gtk.css left unchanged', run.stderr)

    def test_replace_file(self):
        path = self.folder / 'new'
        gtk_refresh.replace_file(path, b'one', 0o600)
        gtk_refresh.replace_file(path, b'two', 0o640)
        self.assertEqual((path.read_bytes(), stat.S_IMODE(path.stat().st_mode)), (b'two', 0o640))
        path.unlink()
        path.mkdir()
        with self.assertRaises(OSError):
            gtk_refresh.replace_file(path, b'three', 0o600)
        self.assertEqual({entry.name for entry in self.folder.iterdir()}, {'atmosphera.css', 'new'})

    def test_many_comments_in_another_import(self):
        # Splitting these comments in every possible way would never finish.
        script = ('import importlib.util, pathlib, sys; '
                  'spec = importlib.util.spec_from_file_location("g", sys.argv[1]); '
                  'g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g); '
                  'print(g.css_imports("@import " + "/*x*/" * 60 + "\'mine.css\' screen;"))')
        run = subprocess.run([sys.executable, '-B', '-c', script, str(THEMING / 'gtk-refresh.py')],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(run.stdout.strip(), '[]', run.stderr)

    def test_missing_colors_change_nothing(self):
        self.colors.unlink()
        self.css.write_text(f'{OLD_IMPORT}\n')
        self.assertFalse(self.ensure())
        self.assertEqual(self.css.read_text(), f'{OLD_IMPORT}\n')

    def test_import_scanner(self):
        css = f'a {{ b: c; }} {IMPORT} @import "x.css" print; @import url(y.css);'
        self.assertEqual([(css[start:end], target) for start, end, target in gtk_refresh.css_imports(css)],
                         [(IMPORT, 'atmosphera.css'), ('@import url(y.css);', 'y.css')])
        self.assertTrue(gtk_refresh.is_import_of('./atmosphera.css', self.folder, 'atmosphera.css'))
        self.assertFalse(gtk_refresh.is_import_of('../atmosphera.css', self.folder, 'atmosphera.css'))
        self.assertEqual(gtk_refresh.import_gtk_colors('', self.folder), IMPORT + '\n')


if __name__ == '__main__':
    unittest.main()
