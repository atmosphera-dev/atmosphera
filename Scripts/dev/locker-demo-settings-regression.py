#!/usr/bin/env python3
"""The demo lock screen shows what its own settings and the general ones allow.

Runs the packaged LockSession with a stand-in adapter that never grants the lock.
The lock screen it selects is shown in an ordinary window, so this needs a Wayland
session.
"""
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

SOURCE = Path(__file__).resolve().parents[2]
DEMO = SOURCE / 'builtin/plugins/demo-custom-lockscreen'
ALL = ['suspend', 'reboot', 'shut']


def load(name, path):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HARNESS = load('locker_icon_packs', SOURCE / 'Scripts/dev/locker-icon-packs-regression.py')
SCHEMA = load('plugin_schema', SOURCE / 'Scripts/python/src/settings/plugin-schema.py')


class Locker(HARNESS.Locker):
    def __init__(self, configs, profile, name):
        display = Path(os.environ['XDG_RUNTIME_DIR']) / os.environ['WAYLAND_DISPLAY']
        super().__init__(configs, profile, name, QT_QPA_PLATFORM='wayland', WAYLAND_DISPLAY=str(display))

    def state(self):
        lines = [line.split('DEMO_LOCK ', 1)[1] for line in self.text().splitlines() if 'DEMO_LOCK ' in line]
        return json.loads(lines[-1]) if lines else {}

    def shows(self, buttons, media=True, session=True):
        expected = {'builtin': False, 'media': media, 'session': session, 'mask': '\u25cf\u25cf', 'buttons': buttons}
        self.wait(lambda: self.state() == expected, expected)


class DemoSettings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.configs = Path(cls.enterClassContext(TemporaryDirectory())) / 'configs'
        problems = HARNESS.CLOSURE.check_assembly(SOURCE, cls.configs)
        assert not problems, problems
        # The harness starts a fixture of this name.
        shutil.copyfile(SOURCE / 'Scripts/dev/fixtures/locker-demo-settings.qml', cls.configs / 'atmosphera-lockscreen/icon-packs.qml')

    def setUp(self):
        self.profile = HARNESS.Profile(Path(self.enterContext(TemporaryDirectory())))
        self.saved = {}

    def general(self, **values):
        path = self.profile.config / 'settings.json'
        settings = json.loads(path.read_text())
        settings['general'].update(values)
        path.write_text(json.dumps(settings))

    def save(self, name, text):
        """Replace the file in one step, as the shell does."""
        path = self.profile.config / name
        path.parent.mkdir(parents=True, exist_ok=True)
        staged = path.with_name(path.name + '.new')
        staged.write_text(text if isinstance(text, str) else json.dumps(text))
        self.saved[name] = staged.read_bytes()
        staged.replace(path)

    def as_saved(self):
        """The locker only reads the settings: they are still what was last saved."""
        found = {name: (self.profile.config / name).read_bytes() for name in self.saved}
        self.assertEqual(found, self.saved)

    def shows(self, locker, buttons, **settings):
        locker.shows(buttons, **settings)
        self.as_saved()

    def files(self):
        return {str(path.relative_to(self.profile.config)): path.read_bytes()
                for path in self.profile.config.rglob('*') if path.is_file()}

    def locker(self, selection, name='1'):
        self.general(lockScreenPlugin=selection)
        return self.enterContext(Locker(self.configs, self.profile, name))

    def test_schema_is_the_manifests(self):
        manifest = json.loads((DEMO / 'manifest.json').read_text())
        overlays = json.loads((SOURCE / 'Configs/plugin-settings-overlays.json').read_text())
        self.assertEqual((SOURCE / 'Services/Locker/DemoLockSettingsSchema.qml').read_text(), SCHEMA.compile_schema(manifest, overlays)[0])

    def test_defaults(self):
        locker = self.locker('demo-custom-lockscreen')
        self.shows(locker, ALL)

    def test_password_character(self):
        for chosen in (False, True):
            with self.subTest(passwordChars=chosen):
                self.general(passwordChars=chosen)
                locker = self.locker('demo-custom-lockscreen', str(chosen))
                self.shows(locker, ALL)
                self.assertNotRegex(locker.text(), r'LockScreenView\.qml\[[0-9:]+\]: Unable to assign')

    def test_own_settings_live_and_unchanged(self):
        self.save('settings/plugins/demo-custom-lockscreen.json', {'showSessionButtons': False, 'showMediaControls': False, 'other': 1})
        self.general(showHibernateOnLockScreen=True)
        locker = self.locker('demo-custom-lockscreen')
        self.shows(locker, [], media=False, session=False)
        self.save('settings/plugins/demo-custom-lockscreen.json', {'showMediaControls': False})
        self.shows(locker, ['suspend', 'hibernate', 'reboot', 'shut'], media=False)
        before = self.files()
        locker.__exit__()
        self.as_saved()
        self.assertEqual(self.files(), before, 'the locker wrote to the profile')

    def test_general_switch_hides_every_button(self):
        self.general(showSessionButtonsOnLockScreen=False, showHibernateOnLockScreen=True)
        self.shows(self.locker('demo-custom-lockscreen'), [])

    def test_each_installed_demo_has_its_own_settings(self):
        self.save('settings/plugins/abc123:demo-custom-lockscreen.json', {'showSessionButtons': False})
        self.save('settings/plugins/def456:demo-custom-lockscreen.json', {'showMediaControls': False})
        self.shows(self.locker('abc123:demo-custom-lockscreen', 'first'), [], session=False)
        self.shows(self.locker('def456:demo-custom-lockscreen', 'second'), ALL, media=False)
        self.shows(self.locker('demo-custom-lockscreen', 'third'), ALL)

    def test_older_settings_file(self):
        self.save('plugins/demo-custom-lockscreen/settings.json', {'showSessionButtons': False})
        self.shows(self.locker('demo-custom-lockscreen', 'alone'), [], session=False)
        self.save('settings/plugins/demo-custom-lockscreen.json', {'showMediaControls': False})
        self.shows(self.locker('demo-custom-lockscreen', 'replaced'), ALL, media=False)

    def test_damaged_settings_still_give_a_lock_screen(self):
        self.save('settings/plugins/demo-custom-lockscreen.json', '{"showSessionButtons": fal')
        locker = self.locker('demo-custom-lockscreen')
        self.shows(locker, ALL)
        locker.wait_ready()

    def test_other_lock_screens_are_the_built_in_one(self):
        for index, selection in enumerate(('default', '', 'abc123:other', '../demo-custom-lockscreen')):
            with self.subTest(selection=selection):
                locker = self.locker(selection, str(index))
                locker.wait(lambda: locker.state().get('builtin') is True, 'the built-in lock screen')
                locker.wait_ready()


if __name__ == '__main__':
    unittest.main()
