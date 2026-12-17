#!/usr/bin/env python3
"""Exercise the CLI transaction with real niri and a private Arch guest profile."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest


class SessionConfig(unittest.TestCase):
    def setUp(self):
        self.home = WORK / self._testMethodName
        self.niri = self.home / '.config' / 'niri'
        self.niri.mkdir(parents=True)
        self.base = self.niri / 'config.kdl'
        self.wrapper = self.niri / 'atmosphera-session.kdl'
        self.baseline = self.niri / 'atmosphera.kdl'
        self.baseline_source = self.home / 'installed.kdl'
        self.baseline_source.write_text('prefer-no-csd\n')
        self.snippets = self.niri.parent / 'atmosphera/niri.d'
        self.snippets.mkdir(parents=True)
        self.env = os.environ | {'HOME': str(self.home), 'XDG_CONFIG_HOME': str(self.niri.parent),
                                 'XDG_DATA_DIRS': str(self.home / 'data'),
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

    def generate(self, *args):
        helper = SOURCE / 'Scripts/python/src/niri/session-config.py'
        return self.command('python3', '-B', str(helper), '--directory', str(self.niri),
                            '--baseline', str(self.baseline_source), *args)

    def test_render_baseline_preserves_unrelated_nodes_and_line_endings(self):
        spec = importlib.util.spec_from_file_location('session_config', SOURCE / 'Scripts/python/src/niri/session-config.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        keep = b'// A comment\r\nspawn-at-startup "other"\r\n'
        spawn = b'spawn-at-startup "qs" "-n" "-c" "atmosphera"\r\n'
        self.assertEqual(module.render_baseline(keep + spawn, False), keep + spawn)
        self.assertEqual(module.render_baseline(keep + spawn, True), keep)

    def test_refreshes_linked_baseline_from_installed_source(self):
        # The old baseline is deliberately invalid: validation must substitute
        # the candidate even under an existing user include of a linked file.
        self.base.write_text('include \\\n "optional"=false r"atmosphera.kdl"\ninclude "unrelated.kdl"\n')
        (self.niri / 'unrelated.kdl').write_text('hotkey-overlay { skip-at-startup; }\n')
        referent = self.home / 'managed.kdl'
        referent.write_text('unknown-old-rules\n')
        self.baseline.symlink_to(referent)
        self.assert_ok(self.generate())
        self.baseline_source.write_text('hotkey-overlay { skip-at-startup; }\n')
        self.assert_ok(self.generate())
        self.assertTrue(self.baseline.is_symlink())
        self.assertEqual(referent.read_bytes(), self.baseline_source.read_bytes())
        self.assert_valid()

    def mock_systemd(self):
        tools = self.home / 'bin'
        tools.mkdir()
        systemctl = tools / 'systemctl'
        systemctl.write_text('''#!/bin/sh
case "$2 $3" in
  "is-active niri.service") printf '%s\\n' "$MOCK_NIRI_STATE" ;;
  "show -p") printf '%s\\n' "$MOCK_SHELL_STATE" ;;
  "show atmosphera.service") printf 'LoadState=%s\\n' "$MOCK_SHELL_STATE" ;;
  "show niri.service")
    printf 'ActiveState=%s\\n' "$MOCK_NIRI_STATE"
    if [ -f "$MOCK_WANTS_LINK" ]; then printf 'Wants=atmosphera.service\\n'; fi ;;
  "show graphical-session.target") printf 'Requires=%s\\n' "$MOCK_GRAPHICAL_REQUIRES" ;;
  "add-wants niri.service")
    if [ "$MOCK_ADD_WANTS" != yes ]; then exit 1; fi
    grep -Fqx 'spawn-at-startup "qs" "-n" "-c" "atmosphera"' "$MOCK_BASELINE" || exit 1
    : > "$MOCK_WANTS_LINK" ;;
  *) exit 2 ;;
esac
''')
        systemctl.chmod(0o700)
        self.env['PATH'] = str(tools) + os.pathsep + self.env['PATH']
        self.wants_link = self.home / 'wants-atmosphera'
        self.env.update(MOCK_NIRI_STATE='active', MOCK_SHELL_STATE='loaded',
                        MOCK_WANTS_LINK=str(self.wants_link), MOCK_GRAPHICAL_REQUIRES='',
                        MOCK_ADD_WANTS='no', MOCK_BASELINE=str(self.baseline))

    def test_auto_systemd_route_requires_enrollment(self):
        self.mock_systemd()
        self.base.write_text('prefer-no-csd\n')
        spawn = b'spawn-at-startup "qs" "-n" "-c" "atmosphera"\n'
        self.baseline_source.write_bytes(spawn)
        for state, shell, enrolled, target, expected in (
                ('active', 'loaded', False, '', spawn),
                ('active', 'loaded', True, '', b''),
                ('active', 'loaded', False, 'atmosphera.service', b''),
                ('inactive', 'loaded', True, '', spawn),
                ('active', 'not-found', True, '', spawn)):
            with self.subTest(state=state, shell=shell, enrolled=enrolled, target=target):
                self.env.update(MOCK_NIRI_STATE=state, MOCK_SHELL_STATE=shell,
                                MOCK_GRAPHICAL_REQUIRES=target)
                if enrolled:
                    self.wants_link.touch()
                else:
                    self.wants_link.unlink(missing_ok=True)
                self.assert_ok(self.generate())
                self.assertEqual(self.baseline.read_bytes(), expected)

    def test_explicit_systemd_route_cannot_bypass_enrollment(self):
        self.mock_systemd()
        self.base.write_text('prefer-no-csd\n')
        spawn = b'spawn-at-startup "qs" "-n" "-c" "atmosphera"\n'
        self.baseline_source.write_bytes(spawn)
        self.assert_ok(self.generate('--systemd-route=no'))
        previous = self.baseline.read_bytes(), self.wrapper.read_bytes()
        result = self.generate('--systemd-route=yes')
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.baseline.read_bytes(), self.wrapper.read_bytes()), previous)
        self.wants_link.touch()
        self.assert_ok(self.generate('--systemd-route=yes'))
        self.assertEqual(self.baseline.read_bytes(), b'')
        self.assert_ok(self.generate('--systemd-route=no'))
        self.assertEqual(self.baseline.read_bytes(), spawn)

    def test_setup_enrolls_systemd_before_removing_spawn(self):
        self.mock_systemd()
        self.base.write_text('prefer-no-csd\n')
        spawn = b'spawn-at-startup "qs" "-n" "-c" "atmosphera"\n'
        self.baseline_source.write_bytes(spawn)
        self.assert_ok(self.generate('--systemd-route=no'))
        previous = self.baseline.read_bytes(), self.wrapper.read_bytes()
        result = self.setup()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.baseline.read_bytes(), self.wrapper.read_bytes()), previous)
        self.env['MOCK_ADD_WANTS'] = 'yes'
        self.base.write_text('not-a-niri-option {}\n')
        self.assertIn('Niri validation failed', self.setup().stderr)
        self.assertFalse(self.wants_link.exists())
        self.assertEqual((self.baseline.read_bytes(), self.wrapper.read_bytes()), previous)
        self.base.write_text('prefer-no-csd\n')
        self.assert_ok(self.setup())
        self.assertTrue(self.wants_link.exists())
        self.assertNotIn(spawn, self.baseline.read_bytes())
        self.assert_valid()

    def test_invalid_baseline_retains_both_live_files(self):
        self.base.write_text('prefer-no-csd\n')
        self.assert_ok(self.generate())
        previous = self.baseline.read_bytes(), self.wrapper.read_bytes()
        self.baseline_source.write_text('nonexistent-baseline-option\n')
        result = self.generate()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('Niri validation failed', result.stderr)
        self.assertEqual((self.baseline.read_bytes(), self.wrapper.read_bytes()), previous)

    def test_valid_enabled_snippet_order_and_missing_id(self):
        self.base.write_text('prefer-no-csd\n')
        a = self.snippets / 'a.kdl'
        luch = self.snippets / 'luch-picker.kdl'
        a.write_text('prefer-no-csd\n')
        luch.write_text('layer-rule { match namespace="^luch-picker$"; background-effect { blur true; }; }\n')
        (self.niri / 'atmosphera-i18n.kdl').touch()
        (self.niri / 'atmosphera-shortcuts-macos.kdl').touch()
        self.assert_ok(self.generate('--environment', 'macos', '--enabled-snippet', luch.name,
                                     '--enabled-snippet', a.name, '--enabled-snippet', 'uninstalled.kdl'))
        self.assert_valid()
        self.assertEqual(self.wrapper.read_text().splitlines()[2:], [
            'include "config.kdl"', 'include "atmosphera.kdl"', f'include "{a}"', f'include "{luch}"',
            'include "atmosphera-i18n.kdl"', 'include "atmosphera-input.kdl"',
            'include "atmosphera-shortcuts-macos.kdl"',
        ])

    def test_invalid_and_recursive_snippets_cannot_replace_previous(self):
        self.base.write_text('prefer-no-csd\n')
        self.assert_ok(self.generate())
        previous = self.baseline.read_bytes(), self.wrapper.read_bytes()
        self.baseline_source.write_text('hotkey-overlay { skip-at-startup; }\n')
        bad = self.snippets / 'broken-test.kdl'
        for code, message in (
            ('not-a-niri-option {}\n', 'not-a-niri-option'),
            (f'include "{self.wrapper}" optional=true\n', 'An include points back'),
        ):
            with self.subTest(code=code):
                bad.write_text(code)
                result = self.generate('--enabled-snippet', bad.name)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn(message, result.stderr)
                self.assertEqual((self.baseline.read_bytes(), self.wrapper.read_bytes()), previous)

    def test_setup_reads_legacy_and_prefers_shard_empty_array(self):
        self.base.write_text('prefer-no-csd\n')
        snippet = self.snippets / 'luch picker.kdl'
        snippet.write_text('prefer-no-csd\n')
        settings = self.snippets.parent
        (settings / 'settings.json').write_text(json.dumps({
            'compositor': {'niri': {'enabledSnippets': [snippet.name]}},
        }))
        self.assert_ok(self.setup())
        self.assertIn(f'include "{snippet}"', self.wrapper.read_text())
        (settings / 'settings').mkdir()
        (settings / 'settings/compositor.json').write_text('{"niri":{"enabledSnippets":[]}}')
        self.assert_ok(self.setup())
        self.assertNotIn(snippet.name, self.wrapper.read_text())
        self.assert_valid()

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
    sys.path.insert(0, str(SOURCE / 'Scripts/python/src/niri'))
    WORK = args.work.resolve()
    WORK.mkdir(mode=0o700)
    unittest.main(argv=[__file__], verbosity=2)
