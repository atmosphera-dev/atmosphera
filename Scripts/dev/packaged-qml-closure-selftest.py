#!/usr/bin/env python3
"""Check that omissions from every curated config fail the package gate."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


SOURCE = Path(__file__).resolve().parents[2]
SPEC = spec_from_file_location('packaged_qml_closure', Path(__file__).with_name('packaged-qml-closure-check.py'))
CHECK = module_from_spec(SPEC)
SPEC.loader.exec_module(CHECK)


class ClosureTests(unittest.TestCase):
    def test_omission_in_any_curated_entry_fails(self):
        with TemporaryDirectory() as folder:
            configs = Path(folder) / 'configs'
            self.assertEqual(CHECK.check_assembly(SOURCE, configs), [])
            for entry, file, expected in (
                    ('atmosphera-lockscreen', 'LockSession.qml', 'shell.qml -> LockSession.qml'),
                    ('atmosphera-lockscreen', 'Helpers/PluginInstallDirectory.js',
                     'Services/Plugins/InstalledPluginReader.qml -> ../../Helpers/PluginInstallDirectory.js'),
                    ('atmosphera-lockscreen', 'Helpers/PluginEntryPath.js',
                     'Services/UI/IconRegistry.qml -> ../../Helpers/PluginEntryPath.js'),
                    ('atmosphera-emergency-lock', 'EmergencyLock.qml', 'shell.qml -> EmergencyLock.qml'),
                    ('atmosphera/Quickshell/atmosphera-settings-query', 'Helpers/PluginSourceIdentity.js',
                     'Commons/SettingsStore.qml -> ../Helpers/PluginSourceIdentity.js'),
                    ('atmosphera/Quickshell/atmosphera-settings-query', 'Helpers/sha256.js',
                     'Helpers/PluginSourceIdentity.js -> sha256.js')):
                with self.subTest(entry=entry):
                    dependency = configs / entry / file
                    contents = dependency.read_bytes()
                    dependency.unlink()
                    try:
                        failures = CHECK.check_curated_entries(SOURCE, configs)
                        self.assertIn(f'{Path(entry).name}/{expected}', failures)
                    finally:
                        dependency.write_bytes(contents)
            self.assertEqual(CHECK.check_curated_entries(SOURCE, configs), [])

    def test_missing_entry_point_fails(self):
        with TemporaryDirectory() as folder:
            configs = Path(folder) / 'configs'
            self.assertEqual(CHECK.check_assembly(SOURCE, configs), [])
            (configs / 'atmosphera-emergency-lock/shell.qml').unlink()
            self.assertEqual(CHECK.check_curated_entries(SOURCE, configs), [
                'atmosphera-emergency-lock: expected exactly one assembled shell.qml, found 0'])


if __name__ == '__main__':
    unittest.main()
