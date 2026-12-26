#!/usr/bin/env python3
"""What the Nix proofs run their recipe and installed helper with; guest only.

    TMPDIR=/guest/disk python3 -B Scripts/dev/nix-proof-environment-regression.py

Needs a Wayland session for the helper. No Nix: with nix-instantiate installed
it also evaluates the package recipe with its real and with drifted arguments.
"""
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1]
sys.path.insert(0, str(HERE))

from fixtures.idle_package_observer import foreign_modules, without_python_overrides  # noqa: E402
from nix_assembly_support import run_install_phase  # noqa: E402

OBSERVER = HERE / 'fixtures/idle_package_observer.py'
# The shell's own module, but it always sees a compositor with this protocol.
FOREIGN = (SOURCE / 'Scripts/python/wayland_registry.py').read_text() + '''

def globals_snapshot():
    return {1: (b"ext_idle_notifier_v1", 2)}
'''


class Work(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])))


class InstallPhase(Work):
    def setUp(self):
        super().setUp()
        self.source = self.work / 'source'
        self.source.mkdir()
        self.unit = self.source / 'unit file'
        self.unit.write_text("ExecStart=/usr/bin/tool 'a b'\nExecStop=/usr/bin/tool\n")
        self.unit.chmod(0o444)
        self.stage = self.work / 'stage'

    def run_phase(self, phase):
        return run_install_phase(phase, self.source, self.work / 'unpacked', self.stage, os.environ)

    def test_the_phase_works_on_a_writable_copy(self):
        self.source.chmod(0o555)
        self.addCleanup(self.source.chmod, 0o755)
        self.run_phase('mkdir -p "$out"; echo more >> "unit file"; cp "unit file" new "$out" 2>/dev/null || cp "unit file" "$out"')
        self.assertTrue((self.stage / 'unit file').read_text().endswith('more\n'))
        self.assertNotIn('more', self.unit.read_text())

    def test_literal_replacements_keep_the_mode(self):
        self.run_phase('mkdir -p "$out"; install -m640 "unit file" "$out/unit"\n'
                       'substituteInPlace "$out/unit" \\\n  --replace-fail "/usr/bin/tool \'a b\'" "/nix/it\'s \\\\1 & \\$x" \\\n'
                       '  --replace-fail ExecStop= ExecReload=')
        unit = self.stage / 'unit'
        self.assertEqual(unit.read_text(), "ExecStart=/nix/it's \\1 & $x\nExecReload=/usr/bin/tool\n")
        self.assertEqual(stat.S_IMODE(unit.stat().st_mode), 0o640)

    def test_what_the_recipe_got_wrong_stops_the_phase(self):
        for arguments, message in (("--replace-fail /usr/bin/missing x", "pattern '/usr/bin/missing' is not in"),
                                   ('--replace-warn tool x', 'unsupported argument --replace-warn'),
                                   ('--replace-fail tool', 'needs two values'), ('', 'nothing to replace')):
            with self.subTest(arguments=arguments):
                shutil.rmtree(self.work / 'unpacked', ignore_errors=True)
                with self.assertRaisesRegex(RuntimeError, message):
                    self.run_phase('mkdir -p "$out"; substituteInPlace "unit file" ' + arguments + '; touch "$out/after"')
                self.assertFalse((self.stage / 'after').exists())


class InstalledHelper(Work):
    """The observer against an installed tree, with what could shadow its modules."""
    def setUp(self):
        super().setUp()
        self.package = self.work / 'package'
        self.scripts = self.package / 'share/atmosphera/Scripts/python'
        self.scripts.mkdir(parents=True)
        for name in ('idle-input-protocol.py', 'wayland_registry.py'):
            shutil.copy2(SOURCE / 'Scripts/python' / name, self.scripts)
        self.foreign = self.work / 'foreign'
        self.foreign.mkdir()
        (self.foreign / 'wayland_registry.py').write_text(FOREIGN)
        self.receipt = self.work / 'child.json'

    def observe(self, observer=OBSERVER, **environment):
        result = subprocess.run([sys.executable, '-B', str(observer), str(self.scripts / 'idle-input-protocol.py'), str(self.receipt)],
                                env=without_python_overrides(os.environ) | environment, cwd=self.foreign,
                                text=True, capture_output=True, timeout=30)
        return result, json.loads(self.receipt.read_text()) if self.receipt.exists() else None

    def test_the_helper_finds_its_installed_sibling(self):
        result, seen = self.observe()
        self.assertEqual(foreign_modules(seen, self.package), {})
        self.assertTrue(seen['libraries'], 'no real registry read')
        self.assertEqual(result.returncode, 0 if seen['supported'] else 1)

    def test_nothing_shadows_the_installed_sibling(self):
        observer = self.foreign / 'observer.py'
        shutil.copy2(OBSERVER, observer)
        for name, arguments in (('PYTHONPATH', dict(PYTHONPATH=str(self.foreign))), ('beside the observer', dict(observer=observer))):
            with self.subTest(name):
                _, seen = self.observe(**arguments)
                self.assertEqual(foreign_modules(seen, self.package), {})
                self.assertTrue(seen['libraries'], 'no real registry read')

    def test_a_foreign_sibling_is_named(self):
        (self.scripts / 'wayland_registry.py').unlink()
        result, seen = self.observe(PYTHONPATH=str(self.foreign))
        self.assertEqual((result.returncode, seen['supported']), (0, True))
        self.assertEqual(foreign_modules(seen, self.package), {'registry': str(self.foreign / 'wayland_registry.py')})

    def test_a_missing_sibling_fails(self):
        (self.scripts / 'wayland_registry.py').unlink()
        result, seen = self.observe()
        self.assertNotEqual(result.returncode, 0)
        self.assertIsNone(seen)
        self.assertIn('wayland_registry', result.stderr)

    def test_an_old_compositor_fails_after_the_receipt(self):
        (self.scripts / 'wayland_registry.py').write_text(FOREIGN.replace(', 2)', ', 1)'))
        result, seen = self.observe()
        self.assertEqual((result.returncode, seen['supported']), (1, False))

    def test_python_overrides_are_dropped(self):
        self.assertEqual(without_python_overrides(dict(PATH='/bin', PYTHONPATH='/x', PYTHONHOME='/y')),
                         dict(PATH='/bin', PYTHONNOUSERSITE='1'))


@unittest.skipUnless(shutil.which('nix-instantiate'), 'nix-instantiate is not installed')
class PackageArguments(Work):
    def evaluate(self, recipe=None):
        return subprocess.run(['nix-instantiate', '--eval', '--read-write-mode', '--strict', '--json',
            str(HERE / 'fixtures/locker-nix-assembly.nix'), '--arg', 'calendarSupport', 'false', *(['--arg', 'recipe', str(recipe)] if recipe else [])],
            env=dict(os.environ, NIX_REMOTE=str(self.work / 'nix'), XDG_CACHE_HOME=str(self.work / 'cache')),
            text=True, capture_output=True, timeout=90)

    def test_the_fixture_passes_what_the_recipe_takes(self):
        result = self.evaluate()
        self.assertEqual(result.returncode, 0, result.stderr)
        recipe = json.loads(result.stdout)
        self.assertIn('/dependencies/xremap-niri/bin/xremap', recipe['installPhase'])
        self.assertIn('/dependencies/quickshell/bin', recipe['preFixup'])

    def test_drifted_arguments_are_named(self):
        for formals, message in (('stdenvNoCC, newtool, ...', 'fixture lacks package arguments: newtool'),
                                 ('lib, stdenvNoCC', 'fixture passes retired package arguments: .*brightnessctl')):
            with self.subTest(formals=formals):
                recipe = self.work / 'recipe.nix'
                recipe.write_text('{ ' + formals + ' }: stdenvNoCC.mkDerivation { }\n')
                result = self.evaluate(recipe)
                self.assertNotEqual(result.returncode, 0)
                self.assertRegex(result.stderr, message)


if __name__ == '__main__':
    unittest.main(verbosity=2)
