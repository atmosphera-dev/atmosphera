#!/usr/bin/env python3
"""Compare the file-only settings paths with the shell's own, in the guest.

The QML answer comes from the real SettingsPaths singleton. The keyd bootstrap
runs as namespace root over a private /etc, so the guest's own is not touched.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[2]
MARKER = 'ATMOSPHERA_HELPER_PROFILE:'
VARIABLES = ('XDG_CONFIG_HOME', 'ATMOSPHERA_CONFIG_DIR', 'ATMOSPHERA_SETTINGS_FILE')
sys.path.insert(0, str(SOURCE / 'Scripts/python/src'))


class SettingsProfileTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix='settings-profile-')
        self.addCleanup(work.cleanup)
        self.home = Path(work.name).resolve()
        self.env = {key: value for key, value in os.environ.items() if key not in VARIABLES}
        self.env['HOME'] = str(self.home)

    def save(self, path, values):
        path = self.home / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(values))

    def shell_paths(self, env):
        env = env | dict(QT_QPA_PLATFORM='offscreen', QML_DISABLE_DISK_CACHE='1', ATMOSPHERA_QUERY_PROFILE='1')
        env.pop('WAYLAND_DISPLAY', None)
        query = self.home / 'query'
        if not query.exists():  # The query only loads next to its packaged imports.
            subprocess.run(['bash', str(SOURCE / 'Scripts/bash/install-settings-query'), str(SOURCE), str(query)],
                           check=True, timeout=20)
        result = subprocess.run(['qs', '-p', str(query / 'Quickshell/atmosphera-settings-query'), '--no-color'], env=env, cwd=self.home,
                                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20)
        reports = [line.split(MARKER, 1)[1] for line in (result.stdout + result.stderr).splitlines() if MARKER in line]
        self.assertEqual(len(reports), 1, result.stdout + result.stderr)
        return json.loads(reports[0])

    def test_paths_match_the_shell(self):
        from settings_profile import settings_profile

        for overrides in ({}, {'XDG_CONFIG_HOME': f'{self.home}//xdg/./config/'},
                          {'ATMOSPHERA_CONFIG_DIR': f'{self.home}/profile/../other/'},
                          {'ATMOSPHERA_CONFIG_DIR': 'relative/profile'},
                          {'ATMOSPHERA_SETTINGS_FILE': f'{self.home}/elsewhere/legacy.json'},
                          {'ATMOSPHERA_CONFIG_DIR': f"{self.home}/it's a \"profile\"",
                           'ATMOSPHERA_SETTINGS_FILE': '../../../../../../../../legacy.json'},
                          {'XDG_CONFIG_HOME': '', 'ATMOSPHERA_CONFIG_DIR': '', 'ATMOSPHERA_SETTINGS_FILE': ''}):
            with self.subTest(overrides=overrides):
                env = self.env | overrides
                profile = settings_profile(env, str(self.home))
                self.assertEqual({'config_home': str(profile.config_home), 'settings_file': str(profile.settings_file),
                                  'overrides_dir': str(profile.overrides_dir)}, self.shell_paths(env))

    def test_saved_sections_prefer_their_own_file(self):
        from settings_profile import (configured_environment, legacy_i18n_checked, saved_sections, settings_profile)

        profile = settings_profile(self.env, str(self.home))
        self.assertIsNone(configured_environment(profile))
        self.assertFalse(legacy_i18n_checked(profile))
        self.save('.config/atmosphera/settings.json', {'bindings': {'environment': 'macos'},
                                                       'inputMethod': {'legacyI18nChecked': True}, 'ui': []})
        self.assertEqual(configured_environment(profile), 'macos')
        self.assertTrue(legacy_i18n_checked(profile))
        self.assertEqual(list(saved_sections(profile, 'ui')), [])
        self.save('.config/atmosphera/settings/bindings.json', {'environment': 'none'})
        self.save('.config/atmosphera/settings/inputMethod.json', {'legacyI18nChecked': False})
        self.assertEqual(configured_environment(profile), 'none')
        self.assertFalse(legacy_i18n_checked(profile))
        (profile.overrides_dir / 'bindings.json').write_text('{')
        self.assertEqual(configured_environment(profile), 'macos')

    def bootstrap_keyd(self, *args, **overrides):
        etc = self.home / 'etc'
        shutil.rmtree(etc, ignore_errors=True)
        etc.mkdir()
        (etc / 'passwd').write_text(f'root:x:0:0::/root:/bin/sh\nguest:x:1000:1000::{self.home}:/bin/sh\n')
        # sudo clears HOME and most of the environment; only explicit values survive.
        env = {'PATH': '/usr/bin', 'HOME': '/root', 'SUDO_USER': 'guest', 'USER': 'root'} | overrides
        script = SOURCE / 'Scripts/bash/atmosphera-bindings-apply-keyd'
        result = subprocess.run(['unshare', '--user', '--map-root-user', '--mount', 'sh', '-c',
                                 'mount --bind "$1" /etc && shift && exec bash "$@"', 'sh', str(etc), str(script), *args],
                                env=env, cwd=self.home, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return (etc / 'keyd/atmosphera').read_text(), result.stderr

    def test_keyd_bootstrap_uses_the_shell_profile(self):
        neutral = (SOURCE / 'Bindings/environments/macos/keyd/atmosphera.stub').read_text()
        layer, log = self.bootstrap_keyd()
        self.assertEqual(layer, neutral)
        self.assertIn('No saved shortcut environment', log)
        self.assertNotEqual(self.bootstrap_keyd('macos')[0], neutral)

        self.save('.config/atmosphera/settings/bindings.json', {'environment': 'macos'})
        self.assertNotEqual(self.bootstrap_keyd()[0], neutral)
        self.save('.config/atmosphera/settings/bindings.json', {'environment': 'none'})
        self.save("it's custom/settings/bindings.json", {'environment': 'macos'})
        self.save('legacy.json', {'bindings': {'environment': 'macos'}})
        self.assertEqual(self.bootstrap_keyd()[0], neutral)
        self.assertNotEqual(self.bootstrap_keyd(ATMOSPHERA_CONFIG_DIR=f"{self.home}/it's custom")[0], neutral)
        self.assertNotEqual(self.bootstrap_keyd(ATMOSPHERA_CONFIG_DIR=f'{self.home}/empty',
                                                ATMOSPHERA_SETTINGS_FILE=f'{self.home}/legacy.json')[0], neutral)

    def test_keyd_refusal_repeats_the_custom_paths(self):
        script = SOURCE / 'Scripts/bash/atmosphera-bindings-apply-keyd'
        for overrides, expected in (({}, f'sudo {script})'),
                                    ({'ATMOSPHERA_CONFIG_DIR': '/a b'}, f'sudo env ATMOSPHERA_CONFIG_DIR=/a\\ b {script})')):
            with self.subTest(overrides=overrides):
                result = subprocess.run(['bash', str(script)], env=self.env | overrides, capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 1)
                self.assertIn(expected, result.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
