#!/usr/bin/env python3
"""Test runners stay out of the profile of the person who starts them; guest only.

Usage: TMPDIR=/guest/disk python Scripts/dev/fixture-profile-selftest.py
The runners' own code prepares each case. Nothing is launched.
"""
import importlib.util
import io
import os
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
SOURCE = HERE.parents[1]
SHELL_PATHS = ('ATMOSPHERA_CONFIG_DIR', 'ATMOSPHERA_CACHE_DIR', 'ATMOSPHERA_STATE_DIR', 'ATMOSPHERA_SETTINGS_FILE')


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), HERE / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up
    spec.loader.exec_module(module)
    return module


def shell_files(env):
    """The settings file and folders a shell started with env uses (Commons/SettingsPaths.qml)."""
    config = env.get('ATMOSPHERA_CONFIG_DIR') or env['XDG_CONFIG_HOME'] + '/atmosphera'
    return dict(config=config, settings=env.get('ATMOSPHERA_SETTINGS_FILE') or config + '/settings.json',
                cache=env.get('ATMOSPHERA_CACHE_DIR') or env['XDG_CACHE_HOME'] + '/atmosphera',
                state=env.get('ATMOSPHERA_STATE_DIR') or env['XDG_STATE_HOME'] + '/atmosphera')


class Started(Exception):
    """The runner reached the point where it would start its shell."""


class ProfileTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])))
        self.personal = self.root / 'personal'
        self.personal.mkdir()
        values = {name: str(self.personal / name.lower()) for name in SHELL_PATHS}
        self.enterContext(patch.dict(os.environ, values))

    def assert_private(self, env, work):
        for name, path in shell_files(env).items():
            self.assertTrue(Path(path).is_relative_to(work), f'{name} is {path}')
        self.assertTrue(Path(env['HOME']).is_relative_to(work), env['HOME'])


class RunnerProfileTests(ProfileTest):
    def started_environment(self, name):
        """Run a runner's main() up to the launch of its shell and return that shell's environment."""
        module, work = load(name), self.root / name
        seen = []

        def launch(_argv, _work, env, _budget):
            seen.append(env)
            raise Started

        if name.endswith('-e2e'):  # these build a pointer helper and ask niri for its outputs first
            module.run = lambda *_args, **_kwargs: '[]'
        with patch.object(module, 'run_harness', launch), \
                patch.object(sys, 'argv', [name, '--source', str(SOURCE), '--workspace', str(work)]), \
                self.assertRaises(Started):
            module.main()
        shutil.rmtree(work / 'shell')
        return seen[0], work

    def test_runners_start_their_shell_on_their_own_profile(self):
        for name in ('panel-cold-load', 'popup-owner-regression', 'presentation-state-regression',
                     'presentation-sequence-regression', 'anchor-identity-regression', 'edge-scroll-e2e',
                     'hot-corners-e2e'):
            with self.subTest(runner=name):
                self.assert_private(*self.started_environment(name))

    def test_migration_runner(self):
        module, work = load('hot-corners-migration-regression'), self.root / 'migration'
        seen = []

        def planner(_shell, _work, env):
            seen.append(env)
            raise Started

        with patch.object(module, 'run_planner', planner), \
                patch.object(sys, 'argv', ['migration', '--source', str(SOURCE), '--workspace', str(work)]):
            with self.assertRaises(Started):
                module.main()
        profile = module.Profile(work, 'case')

        def launch(_argv, _work, env, _budget):
            seen.append(env)
            raise Started

        with patch.object(module, 'run_harness', launch):
            for _ in range(2):  # a profile is started again after its migration
                with self.assertRaises(Started):
                    profile.start(work / 'shell', seen[0])
        for env in seen[1:]:
            self.assert_private(env, profile.root)

    def test_full_shell_probe(self):
        module, work = load('full_shell_probe'), self.root / 'probe'
        seen = []

        def launch(_argv, _work, env, _budget):
            seen.append(env)
            raise Started

        with patch.object(module, 'run_harness', launch), self.assertRaises(Started):
            module.run_probe(SimpleNamespace(source=SOURCE, workspace=work, budget=1.0), '', [])
        self.assert_private(seen[0], work)


class IsolationTests(ProfileTest):
    def test_profile_that_exists_is_refused(self):
        from fixture_profile import isolated_profile
        work = self.root / 'work'
        self.assert_private(isolated_profile(work, home=True), work)
        with self.assertRaises(FileExistsError):
            isolated_profile(work, home=True)

    def test_adopted_environment_leaves_nothing_of_the_callers(self):
        from fixture_profile import adopt_environment
        with patch.dict(os.environ, ATMOSPHERA_PAM_SERVICE='callers', UNRELATED='kept'):
            adopt_environment(dict(ATMOSPHERA_CONFIG_DIR='own'))
            self.assertEqual({key: value for key, value in os.environ.items() if key.startswith('ATMOSPHERA_')},
                             dict(ATMOSPHERA_CONFIG_DIR='own'))
            self.assertEqual(os.environ['UNRELATED'], 'kept')

    def test_harness_refuses_the_callers_own_files(self):
        import presentation_harness
        work = self.root / 'work'
        work.mkdir()
        with patch('presentation_harness.subprocess.Popen', side_effect=AssertionError('started')):
            for name in SHELL_PATHS:
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, name):
                    env = {key: value for key, value in os.environ.items() if key not in SHELL_PATHS}
                    presentation_harness.run_harness(['unused'], work, dict(env, **{name: os.environ[name]}), 1.0)
        self.assertEqual(list(work.iterdir()), [])


class GuestFileTests(ProfileTest):
    def launcher_leg(self, existing):
        """Run the launcher leg up to niri's first load and restore, with these files already in place."""
        module = load('bindings-regression')
        niri = self.root / 'niri'
        niri.mkdir()
        files = {'atmosphera-session.kdl': 'session\n', 'atmosphera-shortcuts-macos.kdl': 'my own layer\n', **existing}
        for name, text in files.items():
            (niri / name).write_text(text)
        loads = []

        def niri_load(_ctx, path):
            loads.append(path.name)
            for name, text in files.items():
                self.assertEqual((niri / name).read_text(), text, name)
            self.assertEqual(path.name == 'atmosphera-session.kdl', len(loads) > 1)
            return len(loads) > 1, 'refused by the test'

        own = {name: niri / getattr(module, name).name for name in dir(module)
               if name.startswith('GUEST_') and getattr(module, name).suffix == '.kdl'}
        with patch.object(module.Ctx, '_discover_session', lambda _self: {}), \
                patch.multiple(module, _niri_load=niri_load, **own):
            ctx = module.Ctx(SOURCE, self.root)
            try:
                module.leg_l1_launcher(ctx)
            finally:
                ctx.restore_all()
                self.assertEqual({path.name: path.read_text() for path in niri.iterdir()}, files)
        return module, loads

    def test_launcher_leg_leaves_the_installed_layer_alone(self):
        _, loads = self.launcher_leg({})
        self.assertEqual(loads, ['post071-test-session.kdl', 'atmosphera-session.kdl'])

    def test_only_the_tested_layer_can_answer(self):
        module = load('bindings-regression')
        base = 'include "atmosphera.kdl"\n'
        for installed in ('include "atmosphera-shortcuts-macos.kdl"\n', 'include "/etc/niri/atmosphera-shortcuts-macos.kdl"\n'):
            with self.subTest(installed=installed):
                self.assertEqual(module.session_with_layer(base + installed, 'own.kdl'), base + 'include "own.kdl"\n')
        self.assertEqual(module.session_with_layer(base, 'own.kdl').split(), (base + 'include "own.kdl"').split())

    def test_launcher_leg_refuses_a_file_it_did_not_make(self):
        from guest_profile import ProfileBlocked
        with self.assertRaisesRegex(ProfileBlocked, 'post071-test-session.kdl'):
            self.launcher_leg({'post071-test-session.kdl': 'not from this run\n'})

    def test_only_the_wanted_compositor_is_named(self):
        from fixture_profile import without_compositors
        inherited = dict(PATH='/bin', NIRI_SOCKET='n', HYPRLAND_INSTANCE_SIGNATURE='h', LABWC_PID='1', SWAYSOCK='s',
                         MANGO_INSTANCE_SIGNATURE='m', XDG_CURRENT_DESKTOP='niri')
        self.assertEqual(without_compositors(inherited), dict(PATH='/bin'))
        self.assertEqual(without_compositors(inherited, 'SWAYSOCK'), dict(PATH='/bin', SWAYSOCK='s'))

    def test_a_copy_of_the_source_is_not_made_inside_it(self):
        module = load('launch-contract-regression')
        source = self.root / 'source'
        source.mkdir()
        for output in (source, source / 'results', source / '../source/results'):
            with self.subTest(output=output), patch.dict(os.environ, SWAYSOCK='s'), patch.object(sys, 'stderr', io.StringIO()) as said, \
                    patch.object(module, 'run_route', side_effect=AssertionError('the run started')), \
                    patch.object(sys, 'argv', ['launch', '--source', str(source), '--output', str(output)]):
                with self.assertRaises(SystemExit):
                    module.main()
                self.assertIn('outside the source', said.getvalue())
        self.assertEqual(list(source.iterdir()), [])

    def test_fcitx5_uses_the_runs_own_profile(self):
        module = load('inputmethod-regression')
        mine = self.root / 'home/.config/fcitx5/profile'
        mine.parent.mkdir(parents=True)
        mine.write_text('my own groups\n')
        ctx = SimpleNamespace(work=self.root / 'work', fcitx_unit='unit')
        started = []
        with patch.multiple(module, HOME=str(self.root / 'home'), wait_for=lambda *_args: (True, 0),
                            systemd_run=lambda _ctx, _unit, _argv, env: started.append(env)):
            module.start_fcitx5(ctx, module.PROFILE_A)
        self.assertEqual(mine.read_text(), 'my own groups\n')
        self.assertEqual((Path(started[0]['XDG_CONFIG_HOME']) / 'fcitx5/profile').read_text(),
                         module.fcitx5_profile(module.PROFILE_A))
        self.assertTrue(Path(started[0]['XDG_CONFIG_HOME']).is_relative_to(ctx.work))


if __name__ == '__main__':
    unittest.main()
