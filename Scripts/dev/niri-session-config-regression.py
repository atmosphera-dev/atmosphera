#!/usr/bin/env python3
"""Exercise the CLI transaction with real niri and a private Arch guest profile."""
import argparse
import os
from pathlib import Path
import subprocess
import unittest


class SessionConfig(unittest.TestCase):
    def setUp(self):
        self.home = WORK / self._testMethodName
        self.niri = self.home / '.config' / 'niri'
        self.niri.mkdir(parents=True)
        self.base = self.niri / 'config.kdl'
        self.wrapper = self.niri / 'atmosphera-session.kdl'
        self.env = os.environ | {'HOME': str(self.home), 'XDG_CONFIG_HOME': str(self.niri.parent),
                                 'XDG_RUNTIME_DIR': str(self.home / 'no-desktop')}
        for key in ('NIRI_SOCKET', 'NIRI_CONFIG', 'DBUS_SESSION_BUS_ADDRESS', 'WAYLAND_DISPLAY'):
            self.env.pop(key, None)

    def command(self, *args):
        return subprocess.run(args, env=self.env, cwd=self.home, capture_output=True, text=True, timeout=30)

    def setup(self):
        return self.command('bash', str(SOURCE / 'Scripts/bash/atmosphera-niri-setup'))

    def assert_ok(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def assert_valid(self):
        self.assert_ok(self.command('niri', 'validate', '--config', str(self.wrapper)))

    def test_first_install_and_rerun(self):
        self.base.write_text('hotkey-overlay { skip-at-startup; }\n')
        original_base = self.base.read_bytes()
        self.assert_ok(self.setup())
        self.assert_valid()
        generated = self.wrapper.read_bytes()
        self.assertIn(b'include "config.kdl"', generated)
        self.assert_ok(self.setup())
        self.assert_valid()
        self.assertEqual(generated, self.wrapper.read_bytes())
        self.assertEqual(original_base, self.base.read_bytes())

    def test_preserves_valid_user_edit(self):
        self.base.write_text('hotkey-overlay { skip-at-startup; }\n')
        self.assert_ok(self.setup())
        related = self.niri / 'user layer.kdl'
        related.write_text('prefer-no-csd\n')
        edited_base = b'include "user layer.kdl"\nhotkey-overlay { skip-at-startup; }\n'
        self.base.write_bytes(edited_base)
        self.assert_ok(self.setup())
        self.assert_valid()
        self.assertEqual(edited_base, self.base.read_bytes())
        self.assertEqual('prefer-no-csd\n', related.read_text())

    def test_rerun_does_not_reseed_retired_i18n(self):
        self.base.write_text('hotkey-overlay { skip-at-startup; }\n')
        self.assert_ok(self.setup())
        i18n = self.niri / 'atmosphera-i18n.kdl'
        migrated = self.wrapper.read_bytes().replace(b'include "atmosphera-i18n.kdl"\n', b'')
        i18n.unlink()
        self.wrapper.write_bytes(migrated)
        self.assert_ok(self.setup())
        self.assert_valid()
        self.assertFalse(i18n.exists())
        self.assertEqual(migrated, self.wrapper.read_bytes())

    def test_existing_input_migration_survives_wrapper_removal(self):
        self.base.write_text('prefer-no-csd\n')
        settings = self.niri.parent / 'atmosphera' / 'settings'
        settings.mkdir(parents=True)
        (settings / 'inputMethod.json').write_text('{"legacyI18nChecked":true}\n')
        self.assert_ok(self.setup())
        self.assert_valid()
        self.assertFalse((self.niri / 'atmosphera-i18n.kdl').exists())

    def test_invalid_first_install_leaves_no_generated_config(self):
        bad = b'MISSING-END {\n'
        self.base.write_bytes(bad)
        result = self.setup()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(result.stderr, 'validation failure was silent')
        self.assertFalse(self.wrapper.exists())
        self.assertEqual(bad, self.base.read_bytes())

    def test_rejects_invalid_edit_without_replacing_previous(self):
        self.base.write_text('hotkey-overlay { skip-at-startup; }\n')
        self.assert_ok(self.setup())
        previous = self.wrapper.read_bytes()
        inode = self.wrapper.stat().st_ino
        bad = b'include "atmosphera.kdl"\nnot-a-niri-option {}\n'
        self.base.write_bytes(bad)
        result = self.setup()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('Niri validation failed', result.stderr)
        self.assertEqual(previous, self.wrapper.read_bytes())
        self.assertEqual(inode, self.wrapper.stat().st_ino)
        self.assertEqual(bad, self.base.read_bytes())

    def test_rejects_indirect_optional_self_include_even_on_first_install(self):
        self.base.write_text('include "child.kdl"\n')
        (self.niri / 'child.kdl').write_text('include r"atmosphera-session.kdl" optional=true\n')
        self.assert_ok(self.command('niri', 'validate', '--config', str(self.base)))
        result = self.setup()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(result.stderr, 'cycle rejection was silent')
        self.assertFalse(self.wrapper.exists())

    def test_cr_separated_optional_include_is_rejected(self):
        self.base.write_bytes(b'prefer-no-csd\rinclude "atmosphera-session.kdl" optional=true\r')
        self.assert_ok(self.command('niri', 'validate', '--config', str(self.base)))
        result = self.setup()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(self.wrapper.exists())

    def test_unicode_escaped_delimiter_in_include_path(self):
        self.base.write_text('include "\\u{22}layer.kdl"\n')
        (self.niri / '"layer.kdl').write_text('prefer-no-csd\n')
        self.assert_ok(self.setup())
        self.assert_valid()

    def test_include_properties_before_path(self):
        self.base.write_text('include "optional"=true "user-layer.kdl"\n')
        self.assert_ok(self.command('niri', 'validate', '--config', str(self.base)))
        self.assert_ok(self.setup())
        self.assert_valid()
        previous = self.wrapper.read_bytes()
        self.base.write_text('include "optional"=true "atmosphera-session.kdl"\n')
        self.assertIn('An include points back', self.setup().stderr)
        self.assertEqual(self.wrapper.read_bytes(), previous)

    def test_preserves_symlinked_wrapper_and_validates_referent(self):
        self.base.write_text('prefer-no-csd\n')
        self.assert_ok(self.setup())
        referent = self.home / 'profile.kdl'
        self.wrapper.rename(referent)
        self.wrapper.symlink_to(referent)
        self.assert_ok(self.setup())
        self.assert_valid()
        self.assert_ok(self.command('niri', 'validate', '--config', str(referent)))
        self.assertEqual(self.wrapper.readlink(), referent)
        previous = referent.read_bytes()
        self.base.write_text('not-a-niri-option {}\n')
        self.assertIn('Niri validation failed', self.setup().stderr)
        self.assertEqual(self.wrapper.readlink(), referent)
        self.assertEqual(referent.read_bytes(), previous)

    def test_exclude_i18n_checks_all_managed_layers(self):
        self.base.write_text('prefer-no-csd\n')
        self.assert_ok(self.setup())
        previous = self.wrapper.read_bytes()
        baseline = self.niri / 'atmosphera.kdl'
        baseline.write_text('include "atmosphera-i18n.kdl"\nprefer-no-csd\n')
        helper = SOURCE / 'Scripts/python/src/niri/session-config.py'
        result = self.command('python3', '-B', str(helper), '--directory', str(self.niri),
                              '--baseline', str(baseline), '--exclude-i18n')
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('still includes atmosphera-i18n.kdl', result.stderr)
        self.assertEqual(self.wrapper.read_bytes(), previous)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--work', required=True, type=Path)
    args = parser.parse_args()
    SOURCE = args.source.resolve()
    WORK = args.work.resolve()
    WORK.mkdir(mode=0o700)
    unittest.main(argv=[__file__], verbosity=2)
