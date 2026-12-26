#!/usr/bin/env python3
"""Nano preservation cases, authored for later execution in an authorized guest.

Set TMPDIR to a disk-backed private workspace. The quoting case uses a tiny
Quickshell fixture containing the production function, not the live registry.
No editor or real user profile is opened. No third-party Python modules needed.
"""

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shlex
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from workspace_guard import require_disk_backed_paths


ROOT = Path(__file__).resolve().parents[2]
THEMING = ROOT / 'Scripts/python/src/theming'
sys.path.insert(0, str(THEMING))
SPEC = importlib.util.spec_from_file_location('nano_mapper', THEMING / 'nano-color-mapper.py')
mapper = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mapper)
from lib.renderer import TemplateRenderer


class NanoPreservation(unittest.TestCase):
    def setUp(self):
        require_disk_backed_paths(os.environ.get('TMPDIR', ''))
        temporary = tempfile.TemporaryDirectory(prefix='nano-preservation-', dir=os.environ['TMPDIR'])
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.target = self.root / 'nanorc'
        self.seed = self.root / 'atmosphera-defaults.nanorc'
        self.palette = dict(primary='#99ddff', secondary='#ffff99',
                            tertiary='#dd99ff', error='#ff9999')
        self.block = mapper.build_generated_block(
            self.palette, mapper.build_color_settings(self.palette))
        self.user = b'# personal caf\xc3\xa9\r\nset tabsize 8\r\nbind ^S savefile main\ninclude "mine/*.nanorc"\n\n# no final newline'

    def publish(self, block=None, defaults=None):
        return mapper.publish_color_block(self.target, block or self.block, defaults)

    def assert_no_staging(self):
        self.assertEqual(list(self.root.glob('.nanorc-*')), [])

    def test_cli_arguments_keep_single_target_and_allow_explicit_seed(self):
        self.assertEqual(mapper.parse_arguments(['a b']).nanorc, Path('a b'))
        self.assertIsNone(mapper.parse_arguments(['nanorc']).defaults)
        self.assertEqual(mapper.parse_arguments(['nanorc', '--defaults', "seed's"]).defaults,
                         Path("seed's"))
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            mapper.parse_arguments([])

    def test_exact_block_removal_and_merge_preserve_surrounding_bytes(self):
        prefix = '# before\r\n\n'
        suffix = self.user.decode('utf-8')
        old = mapper.BEGIN + '\r\nset titlecolor red\r\n' + mapper.END + '\r\n'
        self.assertEqual(mapper.strip_previous_block(prefix + old + suffix), prefix + suffix)
        self.assertEqual(mapper.merge_color_block(prefix + old + suffix, self.block),
                         self.block + prefix + suffix)
        self.assertEqual(mapper.strip_previous_block(prefix + old.rstrip('\r\n')), prefix)
        lookalikes = '  ' + mapper.BEGIN + '\n' + mapper.END + ' extra\n'
        self.assertEqual(mapper.strip_previous_block(lookalikes), lookalikes)
        # A non-newline control character is not a line boundary in nanorc.
        lookalikes = '# comment\v' + mapper.BEGIN + '\n'
        self.assertEqual(mapper.strip_previous_block(lookalikes), lookalikes)

    def test_old_helper_blank_separator_is_preserved_without_growth(self):
        old = self.block + '\n\n' + self.user.decode('utf-8')
        merged = mapper.merge_color_block(old, self.block)
        self.assertEqual(merged, old)
        self.assertEqual(mapper.merge_color_block(merged, self.block), merged)

    def test_registry_renders_away_from_live_user_config(self):
        registry = (ROOT / 'Services/Theming/TemplateRegistry.qml').read_text()
        section = re.search(r'"id": "nano".*?"path": "([^"]+)"', registry, re.DOTALL)
        self.assertIsNotNone(section)
        directory = self.root / '.config/nano'
        directory.mkdir(parents=True)
        live = directory / 'nanorc'
        live.write_bytes(self.user)
        output = self.root / section[1].removeprefix('~/')
        renderer = TemplateRenderer({'dark': self.palette}, verbose=False)

        self.assertEqual(renderer.render_file(ROOT / 'Assets/Templates/nano.nanorc', output),
                         (True, True))
        self.assertEqual(live.read_bytes(), self.user)

    def test_rendered_defaults_first_creation_then_user_edit_and_palette_change(self):
        template = ROOT / 'Assets/Templates/nano.nanorc'
        renderer = TemplateRenderer({'dark': self.palette}, verbose=False)
        self.assertEqual(renderer.render_file(template, self.seed), (True, True))
        seed_bytes = self.seed.read_bytes()
        for default in (b'set linenumbers\n', b'set autoindent\n', b'set tabsize 4\n',
                        b'set tabstospaces\n', b'set indicator\n', b'set trimblanks\n',
                        b'set constantshow\n', b'set zap\n', b'include /usr/share/nano/*.nanorc'):
            self.assertIn(default, seed_bytes)
        self.assertTrue(self.publish(defaults=self.seed))
        self.assertEqual(self.target.read_bytes(), self.block.encode() + seed_bytes)
        edited = self.target.read_bytes().replace(b'set tabsize 4', b'set tabsize 7') + self.user
        self.target.write_bytes(edited)
        changed = dict(self.palette, primary='#ff99cc')
        renderer = TemplateRenderer({'dark': changed}, verbose=False)
        self.assertEqual(renderer.render_file(template, self.seed), (True, True))
        self.assertNotEqual(self.seed.read_bytes(), seed_bytes)
        # Rendering the seed alone must never touch the independent user file.
        self.assertEqual(self.target.read_bytes(), edited)
        block = mapper.build_generated_block(changed, mapper.build_color_settings(changed))
        self.assertNotEqual(block, self.block)
        self.assertTrue(self.publish(block, self.seed))
        self.assertEqual(self.target.read_bytes(), block.encode() + edited[len(self.block.encode()):])
        self.assertEqual(self.target.read_bytes().count(mapper.BEGIN.encode()), 1)
        self.assertEqual(self.target.read_bytes().count(mapper.END.encode()), 1)
        before = self.target.stat()
        self.assertFalse(self.publish(block, self.seed))
        after = self.target.stat()
        self.assertEqual((before.st_ino, before.st_mtime_ns, before.st_mode),
                         (after.st_ino, after.st_mtime_ns, after.st_mode))

    def test_existing_custom_content_and_mode_ignore_seed(self):
        self.target.write_bytes(self.user)
        self.target.chmod(0o640)
        with mock.patch.object(Path, 'read_bytes', autospec=True,
                               side_effect=Path.read_bytes) as read:
            self.assertTrue(self.publish(defaults=self.seed))
        self.assertNotIn(mock.call(self.seed), read.call_args_list)
        self.assertEqual(self.target.read_bytes(), self.block.encode() + self.user)
        self.assertEqual(stat.S_IMODE(self.target.stat().st_mode), 0o640)
        self.assert_no_staging()

    def test_render_reconciles_nanorc_even_when_the_seed_is_unchanged(self):
        config = self.root / 'templates.toml'
        template = ROOT / 'Assets/Templates/nano.nanorc'
        helper = THEMING / 'nano-color-mapper.py'
        hook = shlex.join([sys.executable, '-B', str(helper), str(self.target), '--defaults', str(self.seed)])
        config.write_text('[templates.nano_0]\n'
                          f'input_path = {json.dumps(str(template))}\n'
                          f'output_path = {json.dumps(str(self.seed))}\n'
                          f'post_hook = {json.dumps(hook)}\n')
        with mock.patch.dict(os.environ, HOME=str(self.root)):
            TemplateRenderer({'dark': self.palette}, verbose=False).process_config_file(config)
            expected = self.target.read_bytes()
            self.target.unlink()
            seed_before = self.seed.stat()
            TemplateRenderer({'dark': self.palette}, verbose=False).process_config_file(config)
            self.assertTrue(self.target.exists(), 'unchanged seed skipped Nano reconciliation')
            self.assertEqual(self.target.read_bytes(), expected)
            self.assertEqual(self.seed.stat().st_mtime_ns, seed_before.st_mtime_ns)

    def test_malformed_or_duplicate_markers_never_write(self):
        for malformed in (mapper.BEGIN, mapper.END, mapper.END + '\n' + mapper.BEGIN,
                          mapper.BEGIN + '\n' + mapper.BEGIN + '\n' + mapper.END,
                          self.block + self.block):
            with self.subTest(markers=malformed):
                original = (malformed + '\n').encode() + self.user
                self.target.write_bytes(original)
                with self.assertRaises(ValueError):
                    self.publish()
                self.assertEqual(self.target.read_bytes(), original)
                self.assert_no_staging()

    def test_missing_or_unreadable_required_seed_and_legacy_missing_target(self):
        with self.assertRaises(FileNotFoundError):
            self.publish()
        with self.assertRaises(FileNotFoundError):
            self.publish(defaults=self.seed)
        with mock.patch.object(Path, 'read_bytes', side_effect=PermissionError('seed')):
            with self.assertRaises(PermissionError):
                self.publish(defaults=self.seed)
        self.assertFalse(self.target.exists())
        self.assert_no_staging()

    def test_symlink_remains_and_destination_permissions_are_preserved(self):
        destination = self.root / 'real nanorc'
        destination.write_bytes(self.user)
        destination.chmod(0o604)
        self.target.symlink_to(destination.name)
        link_identity = mapper.file_identity(self.target)
        preimage = mapper.capture_preimage(self.target)
        self.assertEqual(preimage[0], destination)
        self.assertEqual(preimage[3], self.user)
        self.assertTrue(self.publish())
        self.assertEqual(mapper.file_identity(self.target), link_identity)
        self.assertEqual(self.target.readlink(), Path(destination.name))
        self.assertEqual(destination.read_bytes(), self.block.encode() + self.user)
        self.assertEqual(stat.S_IMODE(destination.stat().st_mode), 0o604)

    def test_failed_stage_flush_or_replace_keeps_original(self):
        for owner, operation in ((mapper.tempfile, 'NamedTemporaryFile'),
                                 (mapper.os, 'fsync'), (mapper.os, 'replace')):
            with self.subTest(operation=operation):
                self.target.write_bytes(self.user)
                with mock.patch.object(owner, operation, side_effect=OSError(operation)):
                    with self.assertRaises(OSError):
                        self.publish()
                self.assertEqual(self.target.read_bytes(), self.user)
                self.assert_no_staging()

    def test_partial_staged_write_failure_cleans_only_its_temporary(self):
        self.target.write_bytes(self.user)
        unrelated = self.root / '.nanorc-another-writer'
        unrelated.write_bytes(b'not ours')
        create = mapper.tempfile.NamedTemporaryFile

        def create_failing_stage(*args, **kwargs):
            staged = create(*args, **kwargs)
            write = staged.write

            def partial_write(content):
                write(content[:10])
                raise OSError('partial stage write')

            staged.write = partial_write
            return staged

        with mock.patch.object(mapper.tempfile, 'NamedTemporaryFile',
                               side_effect=create_failing_stage):
            with self.assertRaises(OSError):
                self.publish()
        self.assertEqual(self.target.read_bytes(), self.user)
        self.assertEqual(unrelated.read_bytes(), b'not ours')
        self.assertEqual(list(self.root.glob('.nanorc-*')), [unrelated])

    def test_invalid_utf8_is_rejected_without_changing_original(self):
        original = self.user + b'\xff'
        self.target.write_bytes(original)
        with self.assertRaises(UnicodeError):
            self.publish()
        self.assertEqual(self.target.read_bytes(), original)
        self.assert_no_staging()

    def test_observed_preimage_edit_at_staging_boundary_refuses_publication(self):
        self.target.write_bytes(self.user)
        edit = self.user + b'\n# intervening edit\n'
        fsync = mapper.os.fsync

        def edit_after_flush(fd):
            fsync(fd)
            self.target.write_bytes(edit)

        with mock.patch.object(mapper.os, 'fsync', side_effect=edit_after_flush):
            with self.assertRaisesRegex(ValueError, 'changed before publication'):
                self.publish()
        self.assertEqual(self.target.read_bytes(), edit)
        self.assert_no_staging()

    def test_identity_change_with_identical_bytes_is_rejected(self):
        self.target.write_bytes(self.user)
        replacement = self.root / 'replacement'
        replacement.write_bytes(self.user)
        fsync = mapper.os.fsync

        def replace_after_flush(fd):
            fsync(fd)
            os.replace(replacement, self.target)

        with mock.patch.object(mapper.os, 'fsync', side_effect=replace_after_flush):
            with self.assertRaises(ValueError):
                self.publish()
        self.assertEqual(self.target.read_bytes(), self.user)
        self.assert_no_staging()

    def test_symlink_retarget_before_publication_preserves_both_files(self):
        old, new = self.root / 'old', self.root / 'new'
        old.write_bytes(self.user)
        new.write_bytes(b'# other target')
        self.target.symlink_to(old.name)
        fsync = mapper.os.fsync

        def retarget_after_flush(fd):
            fsync(fd)
            self.target.unlink()
            self.target.symlink_to(new.name)

        with mock.patch.object(mapper.os, 'fsync', side_effect=retarget_after_flush):
            with self.assertRaises(ValueError):
                self.publish()
        self.assertEqual(old.read_bytes(), self.user)
        self.assertEqual(new.read_bytes(), b'# other target')
        self.assertEqual(self.target.readlink(), Path(new.name))
        self.assert_no_staging()

    def test_target_appearing_at_initial_link_is_not_overwritten(self):
        self.seed.write_bytes(self.user)
        link = mapper.os.link

        def appear_then_link(source, destination):
            self.target.write_bytes(b'# appeared after preimage recheck')
            return link(source, destination)

        with mock.patch.object(mapper.os, 'link', side_effect=appear_then_link):
            with self.assertRaises(FileExistsError):
                self.publish(defaults=self.seed)
        self.assertEqual(self.target.read_bytes(), b'# appeared after preimage recheck')
        self.assert_no_staging()

    def test_capture_rejects_read_error_directory_and_edits_during_read(self):
        self.assertIsNone(mapper.file_identity(self.target))
        self.assertIsNone(mapper.capture_preimage(self.target)[3])
        self.target.mkdir()
        with self.assertRaises(ValueError):
            mapper.capture_preimage(self.target)
        self.target.rmdir()
        self.target.write_bytes(self.user)
        with mock.patch.object(Path, 'read_bytes', side_effect=PermissionError('read')):
            with self.assertRaises(PermissionError):
                mapper.capture_preimage(self.target)
        read = Path.read_bytes

        def read_then_edit(path):
            data = read(path)
            path.write_bytes(data + b'\n# changed during read')
            return data

        with mock.patch.object(Path, 'read_bytes', read_then_edit):
            with self.assertRaisesRegex(ValueError, 'changed while reading'):
                mapper.capture_preimage(self.target)

    def test_cli_returns_nonzero_for_read_stage_and_replace_errors(self):
        self.target.write_bytes(self.user)
        for owner, operation in ((mapper, 'capture_preimage'),
                                 (mapper.tempfile, 'NamedTemporaryFile'),
                                 (mapper.os, 'fsync'), (mapper.os, 'replace')):
            with self.subTest(operation=operation):
                with mock.patch.object(mapper, 'load_atmosphera_palette', return_value={}):
                    with mock.patch.object(owner, operation, side_effect=OSError(operation)):
                        with contextlib.redirect_stderr(io.StringIO()):
                            self.assertEqual(mapper.main([str(self.target)]), 1)
                self.assertEqual(self.target.read_bytes(), self.user)
                self.assert_no_staging()
        with mock.patch.object(mapper, 'load_atmosphera_palette', return_value=self.palette):
            self.assertEqual(mapper.main([str(self.target), '--defaults', str(self.seed)]), 0)
        self.assertEqual(self.target.read_bytes(), self.block.encode() + self.user)

    def test_palette_comes_from_the_config_folder_the_shell_uses(self):
        home, xdg, own = (self.root / name for name in ('home', 'xdg', 'own profile'))
        for folder, color in ((home / '.config/atmosphera', '#111111'), (xdg / 'atmosphera', '#222222'),
                              (own, '#333333')):
            folder.mkdir(parents=True)
            (folder / 'colors.json').write_text(json.dumps({'mPrimary': color}))
        for variables, color in (({}, '#111111'), ({'XDG_CONFIG_HOME': str(xdg)}, '#222222'),
                                 ({'XDG_CONFIG_HOME': str(xdg), 'ATMOSPHERA_CONFIG_DIR': f'{own}/'}, '#333333')):
            with self.subTest(variables=variables):
                environment = {name: value for name, value in os.environ.items()
                               if name not in ('XDG_CONFIG_HOME', 'ATMOSPHERA_CONFIG_DIR')}
                environment.update(variables, HOME=str(home))
                with mock.patch.dict(os.environ, environment, clear=True):
                    self.assertEqual(mapper.load_atmosphera_palette(), {'primary': color})

    def test_registry_command_quotes_actual_function_with_spaces_and_apostrophes(self):
        registry = (ROOT / 'Services/Theming/TemplateRegistry.qml').read_text()
        function = re.search(r'  function nanoPostProcess\(shellDir\) \{.*?\n  \}',
                             registry, re.DOTALL)
        self.assertIsNotNone(function)
        shell_dir = self.root / "shell's tree $literal"
        home = self.root / "home's space"
        home.mkdir()
        helper = shell_dir / 'Scripts/python/src/theming/nano-color-mapper.py'
        helper.parent.mkdir(parents=True)
        helper.write_text('import json, sys\nprint(json.dumps(sys.argv))\n')
        fixture = self.root / 'quoting.qml'
        fixture.write_text('import QtQuick\nimport Quickshell\nShellRoot {\n'
                           + function.group() + '\nComponent.onCompleted: {\n'
                           + 'console.log("NANO_COMMAND:" + JSON.stringify(nanoPostProcess('
                           + json.dumps(str(shell_dir)) + '))); Qt.callLater(Qt.quit);\n}\n}\n')
        env = dict(os.environ, HOME=str(home), QT_QPA_PLATFORM='offscreen',
                   XDG_CONFIG_HOME=str(home / '.config'),
                   XDG_CACHE_HOME=str(home / '.cache'),
                   XDG_DATA_HOME=str(home / '.local/share'))
        result = subprocess.run(['qs', '-p', str(fixture), '--no-color'],
                                env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = (result.stdout + result.stderr).splitlines()
        commands = [json.loads(line.split('NANO_COMMAND:', 1)[1])
                    for line in lines if 'NANO_COMMAND:' in line]
        self.assertEqual(len(commands), 1)
        invoked = subprocess.run(['sh', '-c', commands[0]], env=env,
                                 capture_output=True, text=True, timeout=10)
        self.assertEqual(invoked.returncode, 0, invoked.stderr)
        self.assertEqual(json.loads(invoked.stdout),
                         [str(helper), str(home / '.config/nano/nanorc'), '--defaults',
                          str(home / '.config/nano/atmosphera-defaults.nanorc')])


if __name__ == '__main__':
    unittest.main()
