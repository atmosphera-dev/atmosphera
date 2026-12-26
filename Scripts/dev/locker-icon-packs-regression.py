#!/usr/bin/env python3
"""The installed locker uses the icon packs the shell uses, from the same folders.

Runs the packaged LockSession offscreen with a stand-in adapter that never
grants the lock, on profiles written by the real plugin install store.
"""
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest

SOURCE = Path(__file__).resolve().parents[2]
FIXTURES = SOURCE / 'Scripts/dev/fixtures'
sys.path.insert(0, str(SOURCE / 'Scripts/python'))


def load(name, path):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


STORE = load('plugin_install_store', SOURCE / 'Scripts/python/plugin-install-store.py')
CLOSURE = load('packaged_qml_closure', SOURCE / 'Scripts/dev/packaged-qml-closure-check.py')


def write_payload(folder, name, version, icons=None):
    """An icon pack with one icon, named after the pack."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'manifest.json').write_text(json.dumps({
        'id': name, 'name': name, 'version': version, 'author': 'Atmosphera', 'description': 'fixture',
        'entryPoints': {'icons': 'icons.json'}}))
    (folder / 'icons.json').write_text(json.dumps({'icons': icons or {name: {'filename': 'mark.svg'}}}))
    (folder / 'mark.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"/>')
    return folder


class Profile:
    def __init__(self, work):
        self.work = work
        self.config = work / 'home/.config/atmosphera'
        self.plugins = self.config / 'plugins'
        self.plugins.mkdir(parents=True)
        self.states = {}
        settings = json.loads((SOURCE / 'Configs/defaults.json').read_text())
        settings['location'].update(weatherEnabled=False, autoLocate=False)
        (self.config / 'settings.json').write_text(json.dumps(settings))

    def install(self, key, version, icons=None):
        """What the shell's install or update does with a downloaded pack."""
        payload = write_payload(self.work / 'downloads' / key / version, key.split(':')[-1], version, icons)
        folder = self.plugins / key
        with STORE.install_transaction(folder):
            folder.mkdir(exist_ok=True)
            selected = STORE.selection(folder)
            STORE.stage_payload(folder, payload, selected)
            STORE.select_staged(folder, selected, version)
        self.states[key] = {'enabled': True}
        return folder / version

    def install_flat(self, key, version):
        self.states[key] = {'enabled': True}
        return write_payload(self.plugins / key, key.split(':')[-1], version)

    def name_icons(self, key, icons):
        """An installed pack whose manifest was edited afterwards; the store only checks it on install."""
        folder = self.install(key, '1.0.0')
        manifest = json.loads((folder / 'manifest.json').read_text())
        manifest['entryPoints']['icons'] = icons
        (folder / 'manifest.json').write_text(json.dumps(manifest))
        return folder

    def shell_dirs(self, action='scan'):
        """Where the shell runs each plugin from (Registry.getInstalledPluginDir)."""
        rows = STORE.main(action, str(self.plugins), str(self.work / 'builtin'))
        return {key: f"{self.plugins / key}/{row['manifest']['version']}" for key, row in rows.items() if row['manifest']}


class Locker:
    """One run of the installed locker UI, up to the point where it would lock."""

    def __init__(self, configs, profile, name, **environment):
        work = profile.work / name
        runtime = work / 'r'
        runtime.mkdir(parents=True, mode=0o700)
        self.log, self.reports = work / 'locker.log', work / 'reports'
        (profile.config / 'plugins.json').write_text(json.dumps({'version': 7, 'sources': [], 'states': profile.states}))
        home = profile.work / 'home'
        env = {name: value for name, value in os.environ.items() if not name.startswith('ATMOSPHERA_')}
        env.update(HOME=str(home), XDG_CONFIG_HOME=str(home / '.config'), XDG_CACHE_HOME=str(home / '.cache'),
                   XDG_STATE_HOME=str(home / '.local/state'), XDG_RUNTIME_DIR=str(runtime), QT_QPA_PLATFORM='offscreen',
                   ATMOSPHERA_PAM_SERVICE='icon-packs-unused', ICON_PACKS_REPORTS=str(self.reports),
                   ATMOSPHERA_LOCK_ADAPTER=str(FIXTURES / 'locker-icon-packs-adapter.py'))
        env.update(environment)
        with self.log.open('w') as log:
            self.process = subprocess.Popen(['qs', '--no-color', '-n', '-p', str(configs / 'atmosphera-lockscreen/icon-packs.qml')],
                                            env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.process.terminate()
        try:
            self.process.wait(10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()

    def text(self):
        return self.log.read_text(errors='replace')

    def state(self):
        lines = [line.split('ICON_PACKS ', 1)[1] for line in self.text().splitlines() if 'ICON_PACKS ' in line]
        return json.loads(lines[-1]) if lines else {'dirs': {}, 'icons': {}}

    def statuses(self):
        return [json.loads(line) for line in self.reports.read_text().splitlines()] if self.reports.exists() else []

    def wait(self, predicate, what):
        end = time.monotonic() + 60
        while time.monotonic() < end:
            if predicate():
                return
            if self.process.poll() is not None:
                break
            time.sleep(.1)
        raise AssertionError(f'{what} not observed; last state {self.state()}\n{self.text()[-3000:]}')

    def wait_dirs(self, expected):
        self.wait(lambda: self.state()['dirs'] == expected, f'icon packs {expected}')

    def wait_ready(self):
        self.wait(lambda: any(status.get('ready') for status in self.statuses()), 'a lock UI that is ready to lock')


class IconPackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.configs = Path(cls.enterClassContext(TemporaryDirectory())) / 'configs'
        problems = CLOSURE.check_assembly(SOURCE, cls.configs)
        assert not problems, problems
        shutil.copyfile(FIXTURES / 'locker-icon-packs.qml', cls.configs / 'atmosphera-lockscreen/icon-packs.qml')

    def setUp(self):
        self.profile = Profile(Path(self.enterContext(TemporaryDirectory())))

    def locker(self, name='1'):
        return self.enterContext(Locker(self.configs, self.profile, name))

    def test_versioned_pack(self):
        folder = self.profile.install('abc123:pack', '1.0.0')
        self.profile.install('off', '1.0.0')
        self.profile.states['off'] = {'enabled': False}
        locker = self.locker()
        locker.wait_dirs({'abc123:pack': str(folder)})
        self.assertEqual(self.profile.shell_dirs()['abc123:pack'], str(folder))
        self.assertEqual(locker.state()['icons'], {'pack': f'file://{folder}/mark.svg'})
        locker.wait_ready()

    def test_flat_pack(self):
        folder = self.profile.install_flat('abc123:pack', '1.0.0')
        first = self.locker()
        first.wait_dirs({'abc123:pack': str(folder)})
        self.assertEqual(first.state()['icons'], {'pack': f'file://{folder}/mark.svg'})
        # The shell's next start moves the same pack into its version folder.
        moved = self.profile.shell_dirs('bootstrap')
        self.assertEqual(moved, {'abc123:pack': str(folder / '1.0.0')})
        second = self.locker('2')
        second.wait_dirs(moved)
        self.assertEqual(second.state()['icons'], {'pack': f'file://{folder}/1.0.0/mark.svg'})

    def test_selected_version_of_two(self):
        self.profile.install('abc123:pack', '1.0.0')
        self.profile.install('abc123:pack', '2.0.0')
        folder = self.profile.plugins / 'abc123:pack'
        self.locker().wait_dirs({'abc123:pack': str(folder / '2.0.0')})
        STORE.main('rollback', str(self.profile.plugins), 'abc123:pack')
        self.assertTrue((folder / '2.0.0').is_dir())
        self.assertEqual(self.profile.shell_dirs(), {'abc123:pack': str(folder / '1.0.0')})
        second = self.locker('2')
        second.wait_dirs({'abc123:pack': str(folder / '1.0.0')})
        self.assertEqual(second.state()['icons'], {'pack': f'file://{folder}/1.0.0/mark.svg'})

    def test_interrupted_move(self):
        flat = self.profile.install_flat('abc123:pack', '1.0.0')
        backup = flat.rename(flat.with_name('.flat-' + flat.name))
        flat.mkdir()
        self.locker().wait_dirs({'abc123:pack': str(backup)})
        self.assertEqual(self.profile.shell_dirs('bootstrap'), {'abc123:pack': str(flat / '1.0.0')})

    def test_removed_pack_with_a_backup_left(self):
        good = self.profile.install('good', '1.0.0')
        self.profile.install('removed', '1.0.0')
        STORE.main('remove', str(self.profile.plugins), 'removed')
        # Uninstalling used to leave the backup behind.
        write_payload(self.profile.plugins / '.flat-removed', 'removed', '1.0.0')
        self.assertEqual(self.profile.shell_dirs(), {'good': str(good)})
        locker = self.locker()
        locker.wait_ready()
        locker.wait_dirs({'good': str(good)})

    def test_update_while_the_locker_is_open(self):
        old = self.profile.install('abc123:pack', '1.0.0')
        locker = self.locker()
        locker.wait_dirs({'abc123:pack': str(old)})
        self.assertIsNone(locker.process.poll())
        new = self.profile.install('abc123:pack', '2.0.0')
        self.assertEqual(self.profile.shell_dirs(), {'abc123:pack': str(new)})
        self.assertEqual(locker.state()['dirs'], {'abc123:pack': str(old)})
        self.assertTrue((old / 'mark.svg').is_file())
        self.locker('2').wait_dirs({'abc123:pack': str(new)})
        self.assertIsNone(locker.process.poll())

    def test_damaged_packs_cost_only_themselves(self):
        good = self.profile.install('good', '1.0.0')
        # The shell has no folder for these three either.
        (self.profile.install('manifest', '1.0.0') / 'manifest.json').write_text('{')
        shutil.rmtree(self.profile.install('missing', '1.0.0'))
        (self.profile.install('selection', '1.0.0').parent / STORE.SELECTION).write_text('{')
        # These have a folder, but no icon set that can be used.
        (self.profile.install('icons', '1.0.0') / 'icons.json').unlink()
        self.profile.install('entry', '1.0.0', {'entry': None})
        self.assertEqual(set(self.profile.shell_dirs()), {'good', 'icons', 'entry'})

        locker = self.locker()
        for name in ('icons', 'entry'):
            locker.wait(lambda: f'Failed to load icon set for plugin: {name}' in locker.text(), f'a warning about {name}')
        locker.wait_dirs({'good': str(good)})
        self.assertEqual(locker.state()['icons'], {'good': f'file://{good}/mark.svg'})
        locker.wait_ready()

    def test_icons_path_is_data(self):
        good = self.profile.install('good', '1.0.0')
        self.profile.name_icons('quoted', 'a"]; Component.onCompleted: console.warn("ICON_PACK_" + "RAN"); property var rest: ["')
        locker = self.locker()
        locker.wait(lambda: 'Failed to load icon set for plugin: quoted' in locker.text(), 'a warning about quoted')
        locker.wait_dirs({'good': str(good)})
        self.assertNotIn('ICON_PACK_RAN', locker.text())
        locker.wait_ready()

    def test_names_with_url_characters(self):
        folder = self.profile.name_icons('odd', 'icons 100%25.json?v=2')
        (folder / 'icons.json').unlink()
        (folder / 'icons 100%25.json').write_text(json.dumps({'icons': {'odd': {'filename': 'mark #1.svg'}}}))
        locker = self.locker()
        locker.wait_dirs({'odd': str(folder)})
        self.assertEqual(locker.state()['icons'], {'odd': f'file://{folder}/mark %231.svg'})

    def test_icons_path_stays_inside_the_pack(self):
        good = self.profile.install('good', '1.0.0')
        outside = write_payload(self.profile.work / 'outside', 'outside', '1.0.0') / 'icons.json'
        self.profile.name_icons('absolute', str(outside))
        self.profile.name_icons('above', os.path.relpath(outside, self.profile.plugins / 'above/1.0.0'))
        (self.profile.name_icons('linked', 'link.json') / 'link.json').symlink_to(outside)
        locker = self.locker()
        for name in ('absolute', 'above', 'linked'):
            locker.wait(lambda: f'Failed to load icon set for plugin: {name}' in locker.text(), f'a warning about {name}')
        locker.wait_dirs({'good': str(good)})

    def test_file_names_stay_inside_the_pack(self):
        outside = write_payload(self.profile.work / 'outside', 'outside', '1.0.0') / 'mark.svg'
        folder = self.profile.install('pack', '1.0.0')
        above = os.path.relpath(outside, folder)
        names = {'inside': 'mark.svg', 'colon': 'mdi:home.svg', 'above': above, 'back': f'svg/../{above}',
                 'broken': 'mark.svg\n', 'split': '.\n./mark.svg'}
        (folder / 'icons.json').write_text(json.dumps({
            'font': {'file': above}, 'icons': {name: {'filename': file} for name, file in names.items()}}))
        locker = self.locker()
        locker.wait_dirs({'pack': str(folder)})
        self.assertEqual(locker.state()['icons'], {**dict.fromkeys(names, ''), 'inside': f'file://{folder}/mark.svg',
                                                   'colon': f'file://{folder}/mdi:home.svg'})
        self.assertEqual(locker.state()['fonts'], {'pack': ''})
        self.assertIn('Refused a file name outside the icon set of pack', locker.text())
        locker.wait_ready()

    def test_manifest_text_cannot_speak_for_another_pack(self):
        packs = {name: str(self.profile.install(name, '1.0.0')) for name in ('first', 'second')}
        for name in packs:
            # Both record formats this listing has had, for every pack in it.
            unused = self.profile.plugins / name / '9.0.0'
            unused.mkdir()
            (unused / 'manifest.json').write_text('{}' + ''.join(
                f'\n@@PLUGIN_FILE@@{other}/selection\n{{\n@{index} selection\n{{' for index, other in enumerate(packs)))
        self.assertEqual(self.profile.shell_dirs(), packs)
        self.locker().wait_dirs(packs)

    def test_no_plugins_at_all(self):
        shutil.rmtree(self.profile.plugins)
        self.profile.states['abc123:pack'] = {'enabled': True}
        self.locker().wait_ready()


if __name__ == '__main__':
    unittest.main()
