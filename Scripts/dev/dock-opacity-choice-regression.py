#!/usr/bin/env python3
"""A stored dock opacity makes the dock's opacity its own once; turned off, it stays off. VM only."""
import json
import os
import unittest

from service_fixture import probe, service_fixture

OPACITY = {'backgroundOpacity': 0.5}
PROBE = probe('''    function ready(): bool { return Settings.isLoaded; }
    function separate(): bool { return Settings.data.dock.useSeparateOpacity; }
    function turn(on: bool) { Settings.data.dock.useSeparateOpacity = on; }
    function resetTab() { Settings.resetSection("dock"); }
    function resetToggle() { Settings.resetValue("dock.useSeparateOpacity"); }
''', 'import qs.Commons')


class DockOpacityChoice(unittest.TestCase):
    def setUp(self):
        for name in [name for name in os.environ if name.startswith('ATMOSPHERA_') or name in ('XDG_CONFIG_HOME', 'XDG_STATE_HOME')]:
            self.addCleanup(os.environ.__setitem__, name, os.environ.pop(name))

    def follow(self, old, section, *steps):
        """After each step, and after a restart, the dock follows the bar."""
        with service_fixture('dock-opacity') as fixture:
            config = fixture.work / '.config/atmosphera'
            (config / 'settings').mkdir(parents=True)
            stored = config / 'settings/dock.json'
            (config / 'settings.json').write_text(json.dumps(dict(old, settingsVersion=67)))
            if section:
                stored.write_text(json.dumps(section))
            fixture.real_settings()

            def start():
                fixture.start(PROBE)
                fixture.wait(lambda: fixture.call('ready') == 'true', 'settings loaded')

            def saved():
                return json.loads(stored.read_text()) if stored.exists() else {}
            start()
            self.assertEqual(fixture.call('separate'), 'true', 'the opacity a profile has stored')
            for step in steps:
                with self.subTest(step=step):
                    fixture.call(*step)
                    self.assertEqual(fixture.call('separate'), 'false')
                    fixture.wait(lambda: saved().get('useSeparateOpacity') is False, 'false in the file')
                    fixture.stop()
                    start()
                    self.assertEqual(fixture.call('separate'), 'false', 'after a restart')

    def test_in_the_section_file(self):
        self.follow({}, OPACITY, ('turn', False), ('resetToggle',), ('resetTab',))

    def test_reset_without_turning_it_off_first(self):
        self.follow({}, OPACITY, ('resetToggle',))

    def test_in_the_old_file(self):
        self.follow({'dock': OPACITY}, {}, ('turn', False), ('resetToggle',), ('resetTab',))

    def test_the_tab_alone(self):
        self.follow({'dock': OPACITY}, {}, ('resetTab',))


if __name__ == '__main__':
    unittest.main(verbosity=2)
