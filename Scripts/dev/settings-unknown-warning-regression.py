#!/usr/bin/env python3
"""Which old settings are reported as unknown when the shell reads its files, VM only."""
import json
import os
import re
import unittest

from service_fixture import probe, service_fixture

WARNING = re.compile(r'Ignoring unknown setting:\s*([\w.]+)')
OLD = {
    'ui': {'settingsPanelAttachToBar': True},
    'systemMonitor': {'enableNvidiaGpu': True},
    'bar': {'transparent': True, 'floating': True, 'edgeScrolling': True},
    'templates': {'gtk': True, 'notATemplate': True},
    'wallpaper': {'randomEnabled': True, 'recursiveSearch': True, 'transitionEdgeSmoothness': 0.1, 'useWallhaven': True, 'monitorPools': {}},
    'notifications': {'batteryWarningThreshold': 20, 'batteryCriticalThreshold': 5},
    'controlCenter': {'openAtMouseOnBarRightClick': True},
    'audio': {'cavaFrameRate': 60},
    'neverExisted': 1,
}
READY = probe('    function ready(): bool { return Settings.isLoaded; }\n'
              '    function framed(): string { return Settings.data.bar.barType; }', 'import qs.Commons')


class UnknownSettings(unittest.TestCase):
    def setUp(self):
        for name in [name for name in os.environ if name.startswith('ATMOSPHERA_') or name in ('XDG_CONFIG_HOME', 'XDG_STATE_HOME')]:
            self.addCleanup(os.environ.__setitem__, name, os.environ.pop(name))

    def warnings(self, expected, legacy, **sections):
        with service_fixture('unknown-settings') as fixture:
            config = fixture.work / '.config/atmosphera'
            (config / 'settings').mkdir(parents=True)
            (config / 'settings.json').write_text(json.dumps(legacy))
            for name, values in sections.items():
                (config / f'settings/{name}.json').write_text(json.dumps(values))
            fixture.real_settings()
            fixture.start(READY)
            fixture.wait(lambda: fixture.call('ready') == 'true', 'settings loaded')
            found = lambda: set(WARNING.findall(re.sub(r'\x1b\[[0-9;]*m', '', fixture.log.read_text(errors='replace'))))
            fixture.wait(lambda: expected <= found(), f'warnings for {expected}')
            self.assertEqual(found(), expected)
            return fixture.call('framed')

    def test_settings_a_migration_has_used(self):
        self.assertEqual(self.warnings({'neverExisted', 'templates.notATemplate'}, dict(OLD, settingsVersion=26)), 'floating')

    def test_settings_no_migration_reads_any_more(self):
        self.warnings({'neverExisted', 'templates.notATemplate', 'templates.gtk', 'ui.settingsPanelAttachToBar', 'systemMonitor.enableNvidiaGpu',
                       'bar.transparent', 'bar.floating', 'wallpaper.randomEnabled', 'wallpaper.recursiveSearch',
                       'notifications.batteryWarningThreshold', 'notifications.batteryCriticalThreshold',
                       'controlCenter.openAtMouseOnBarRightClick', 'audio.cavaFrameRate'}, dict(OLD, settingsVersion=67))

    def test_a_section_file_has_no_version(self):
        self.warnings({'bar.transparent', 'wallpaper.randomEnabled'}, {'settingsVersion': 26},
                      bar={'transparent': True, 'edgeScrolling': True}, wallpaper={'randomEnabled': True, 'useWallhaven': True})


if __name__ == '__main__':
    unittest.main(verbosity=2)
