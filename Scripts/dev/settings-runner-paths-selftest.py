#!/usr/bin/env python3
"""Check runner subprocess boundaries: relative and absolute CLI paths, and no inherited shell profile."""
import ast
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[2]
SHELL_PATHS = ('ATMOSPHERA_CONFIG_DIR', 'ATMOSPHERA_CACHE_DIR', 'ATMOSPHERA_STATE_DIR', 'ATMOSPHERA_SETTINGS_FILE')
QS_CLIENTS = {'ipc', 'kill', 'list', 'log', 'msg'}
# These still pass the caller's profile on. They belong to changes that were open when the check was added.
PENDING = {'bluetooth-pair-regression.py', 'lease-consumer-units.py', 'nano-color-mapper-regression.py',
           'plugin-profile-migration-unit.py', 'theme-ownership-regression.py', 'version-redirect-regression.py'}


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'Scripts/dev' / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def is_shell_command(node):
    """Whether a list, tuple or argument list starts `qs` with options, not one of its client commands."""
    items = node.args if isinstance(node, ast.Call) else getattr(node, 'elts', [])
    words = [item.value if isinstance(item, ast.Constant) else None for item in items]
    for index, word in enumerate(words):
        rest = [other for other in words[index + 1:] if isinstance(other, str)]
        if word in ('qs', '/usr/bin/qs', 'quickshell') and any(other.startswith('-') for other in rest):
            return not QS_CLIENTS.intersection(rest)
    return False


def environment_copies(node):
    """The expressions in this node that hand the whole caller's environment on."""
    found = []
    if isinstance(node, ast.Call):
        called = ast.unparse(node.func)
        if called == 'dict':
            found += node.args[:1]
        if called == 'os.environ.copy':
            found.append(node.func.value)
        found += [word.value for word in node.keywords if word.arg in ('env', None)]
        if (called.split('.')[0] in ('subprocess', 'sp') and node.args and is_shell_command(node.args[0])
                and not {'env', None}.intersection(word.arg for word in node.keywords)):
            return [node]  # no env at all passes everything on
    elif isinstance(node, ast.Dict):
        found += [value for key, value in zip(node.keys, node.values) if key is None]
    elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        found += [node.left, node.right]
    return [item for item in found if ast.unparse(item) == 'os.environ']


def inherited_shell_starts(source):
    """The lines on which a runner that starts a shell passes the caller's own profile on.

    run_harness() refuses such a child itself, and a runner that names all four paths replaces them.
    """
    nodes = list(ast.walk(ast.parse(source)))
    if ('run_harness' in source or all(name in source for name in SHELL_PATHS)
            or not any(is_shell_command(node) for node in nodes)):
        return []
    return sorted({item.lineno for node in nodes for item in environment_copies(node)})


class BoundaryObserved(Exception):
    pass


class RunnerProfiles(unittest.TestCase):
    def test_runners_do_not_pass_the_callers_profile_on(self):
        inherited = {}
        for path in sorted((ROOT / 'Scripts/dev').glob('*.py')):
            lines = inherited_shell_starts(path.read_text())
            if lines and path.name not in PENDING:
                inherited[path.name] = lines
        self.assertEqual(inherited, {}, 'build the environment with fixture_profile.without_shell_overrides() or isolated_profile()')

    def test_every_way_to_inherit_is_found(self):
        start = "subprocess.run(['timeout', '9', 'qs', '-p', probe], env=env)\n"
        for line in ('env = dict(os.environ, A="1")', 'env = dict(os.environ)', 'env = os.environ.copy()',
                     'env = {**os.environ, "A": "1"}', 'env = os.environ | extra', 'env = dict(base, **os.environ)',
                     'env = dict(os.environ, ATMOSPHERA_CONFIG_DIR=config)'):
            with self.subTest(line=line):
                self.assertEqual(inherited_shell_starts(line + '\n' + start), [1])
        for line in ("subprocess.Popen(['qs', '-p', probe], env=os.environ)", "sp.run(['qs', '-p', probe])",
                     "subprocess.run(['dbus-run-session', '--', 'qs', '-p', probe], cwd=work)"):
            with self.subTest(line=line):
                self.assertEqual(inherited_shell_starts(line), [1])

    def test_private_environments_and_clients_pass(self):
        start = "subprocess.run(['qs', '-p', probe], env=env)\n"
        four = 'env = dict(os.environ, ' + ', '.join(name + '=own' for name in SHELL_PATHS) + ')\n'
        for source in ('env = dict(without_shell_overrides(), A="1")\n' + start, 'env = isolated_profile(work)\n' + start,
                       four + start, 'env = dict(os.environ)\nrun_harness(["qs", "-p", probe], work, env, 9)\n',
                       "subprocess.run(['qs', 'ipc', 'call', 'x'], env=dict(os.environ))\n",
                       "subprocess.run(['make'], env=dict(os.environ))\n",
                       "subprocess.run(['pacman', '-Q', 'quickshell', 'niri'])\n", 'path = os.environ["PATH"]\n' + start):
            with self.subTest(source=source):
                self.assertEqual(inherited_shell_starts(source), [])


class RunnerPaths(unittest.TestCase):
    def test_live_input_runner(self):
        for relative in (True, False):
            with self.subTest(relative=relative), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                cli_root = Path(os.path.relpath(root)) if relative else root
                fixture = root / 'source/Scripts/dev/fixtures/settings-live-input.qml'
                fixture.parent.mkdir(parents=True)
                fixture.write_text('import QtQuick\nItem {}\n')
                runtime = root / 'runtime'
                runtime.mkdir()
                observed = []

                def activate(path):
                    self.assertTrue(path.is_absolute(), 'guest profile path')
                    return SimpleNamespace(uuid='12f17a02-25e9-474c-9dae-fea092c2d2be',
                                           console=SimpleNamespace(records=[]), uid=os.getuid(),
                                           child_environment=lambda prefix: {'XDG_RUNTIME_DIR': str(runtime)})

                def observe(argv, *, env, **kwargs):
                    self.assertTrue(Path(env['TMPDIR']).is_absolute(), 'temporary root')
                    self.assertTrue(Path(env['ATMOSPHERA_CONFIG_DIR']).is_absolute(), 'configuration root')
                    self.assertTrue(Path(env['YDOTOOL_SOCKET']).is_absolute(), 'input socket')
                    observed.append(argv)
                    raise BoundaryObserved('live input boundary observed')

                module = load('settings-live-input-regression')
                profile = SimpleNamespace(activate_profile=activate, protect_owned_process=lambda process: None)
                args = ['runner', '--source', str(cli_root / 'source'), '--output', str(cli_root / 'output'),
                        '--work-root', str(cli_root / 'work'), '--guest-profile', str(cli_root / 'profile.json')]
                with patch.object(sys, 'argv', args), patch.dict(sys.modules, guest_profile=profile), patch.object(module.subprocess, 'run', observe):
                    with self.assertRaisesRegex(AssertionError, 'live input boundary observed'):
                        module.main()
                self.assertEqual(len(observed), 1)

    def test_plugin_runners(self):
        for runner in ('plugin-settings-schema-regression', 'plugin-settings-contract-regression'):
            for relative in (True, False):
                with self.subTest(runner=runner, relative=relative), tempfile.TemporaryDirectory() as temporary:
                    root = Path(temporary)
                    cli_root = Path(os.path.relpath(root)) if relative else root
                    current = root / 'plugins/hello-world/manifest.json'
                    old = root / 'frozen/hello-world/manifest.json'
                    for path in (current, old):
                        path.parent.mkdir(parents=True)
                    manifest = {'id': 'hello-world', 'version': '1.2.6', 'metadata': {
                        'defaultSettings': {'message': 'Hello World', 'iconColor': 'primary'},
                        'settingsSchema': {'version': 1, 'fields': {
                            'message': {'type': 'String'}, 'iconColor': {'type': 'String'}}}}}
                    current.write_text(json.dumps(manifest))
                    old.write_text(json.dumps({'id': 'hello-world', 'version': '1.2.5',
                                               'metadata': {'defaultSettings': manifest['metadata']['defaultSettings']}}))
                    args = ['runner', '--output', str(cli_root / 'output'), '--work-root', str(cli_root / 'work')]
                    if runner == 'plugin-settings-schema-regression':
                        args += ['--manifest', str(cli_root / 'plugins/hello-world/manifest.json'),
                                 '--old-manifest', str(cli_root / 'frozen/hello-world/manifest.json')]
                    else:
                        args += ['--plugins', str(cli_root / 'plugins'), '--frozen-plugins', str(cli_root / 'frozen')]

                    def observe(argv, *, cwd, env, **kwargs):
                        # The OS resolves these after chdir(cwd), not in the
                        # invoking runner's original working directory.
                        fixture = Path(argv[argv.index('-p') + 1])
                        self.assertTrue(fixture.is_absolute(), str(fixture))
                        self.assertTrue(fixture.is_file())
                        self.assertTrue(Path(cwd).is_absolute())
                        self.assertTrue(Path(env['XDG_RUNTIME_DIR']).is_absolute())
                        for key in ('SCHEMA_LEGACY', 'SCHEMA_USER', 'CONTRACT_LEGACY', 'CONTRACT_USER'):
                            if key in env:
                                self.assertTrue(Path(env[key]).is_absolute(), key)
                        raise BoundaryObserved

                    module = load(runner)
                    with patch.object(sys, 'argv', args), patch.object(module.subprocess, 'run', observe):
                        with self.assertRaises(BoundaryObserved):
                            module.main()

    def test_contract_root(self):
        module = load('settings-contract-check')
        for relative in (True, False):
            root = Path(os.path.relpath(ROOT)) if relative else ROOT

            def observe(argv, cwd, deadline):
                self.assertTrue(Path(cwd).is_absolute())
                script = Path(argv[2])
                self.assertTrue(script.is_absolute())
                self.assertTrue(script.is_file())
                self.assertEqual(deadline, 300 if script.name == 'check-settings-writes.py' else 120)
                return 0

            with self.subTest(relative=relative), patch.object(module, 'run_command', observe):
                self.assertEqual(module.check(root), 0)


if __name__ == '__main__':
    unittest.main()
