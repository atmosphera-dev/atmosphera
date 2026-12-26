#!/usr/bin/env python3
"""What the Nix package and its generated units install and start.

Guest only; needs nix-instantiate, but no network, store or Nixpkgs:

TMPDIR=<disk workspace>/tmp python3 -B Scripts/dev/nix-service-units-regression.py

Evaluates the real recipe and modules with stand-in dependencies, runs the real
install and wrapper steps, then runs each unit's startup step. This is not a Nix
build, and no unit is started. NIX_SOURCE selects another source tree.
"""
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from workspace_guard import require_disk_backed_paths

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(os.environ.get('NIX_SOURCE', ROOT)).resolve()
FIXTURE = ROOT / 'Scripts/dev/fixtures/nix-service-units.nix'
DOCUMENTS = ('LICENSE', 'CREDITS.md', 'THIRD-PARTY-NOTICES.md')
# The parts of Nixpkgs' setup functions that the recipe uses.
STDENV = r'''
substituteInPlace() {
  local file=$1; shift
  while (($#)); do
    [[ $1 == --replace-fail ]] || return 1
    python3 -c 'import pathlib, sys
path, old, new = pathlib.Path(sys.argv[1]), *sys.argv[2:]
text = path.read_text()
sys.exit(f"{path}: {old} not found") if old not in text else path.write_text(text.replace(old, new))' "$file" "$2" "$3"
    shift 3
  done
}
makeWrapper() {
  local program=$1 wrapper=$2 flags=; shift 2
  while (($#)); do
    case $1 in
      --add-flags) flags+=" $2"; shift 2 ;;
      --prefix|--suffix) shift 4 ;;
      *) return 1 ;;
    esac
  done
  printf '#!/bin/sh\nexec "%s"%s "$@"\n' "$program" "$flags" > "$wrapper"
  chmod +x "$wrapper"
}
makeQtWrapper() { makeWrapper "$@"; }
'''
# Stands in for the packaged Python and reports how it was called.
PYTHON = '#!/usr/bin/env python3\nimport json, sys\nprint(json.dumps(sys.argv[1:]))\n'


class NixPackage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        require_disk_backed_paths(os.environ.get('TMPDIR', ''))
        directory = TemporaryDirectory(prefix='nix-units-', dir=os.environ['TMPDIR'])
        cls.addClassCleanup(directory.cleanup)
        base = Path(directory.name).resolve()
        cls.package = base / 'package'
        python = base / 'dependencies/python3/bin/python3'
        python.parent.mkdir(parents=True)
        python.write_text(PYTHON)
        python.chmod(0o755)
        entries = [str(path.relative_to(SOURCE)) for pattern in ('*', '*/*') for path in SOURCE.glob(pattern)
                   if path.relative_to(SOURCE).parts[0] != '.git']
        (base / 'entries.json').write_text(json.dumps(entries))
        arguments = dict(source=SOURCE, dependencies=base / 'dependencies', package=cls.package, entries=base / 'entries.json')
        evaluated = subprocess.run(
            ['nix-instantiate', '--eval', '--strict', '--json', str(FIXTURE),
             *(word for name, value in arguments.items() for word in ('--argstr', name, str(value)))],
            env=dict(os.environ, NIX_REMOTE='dummy://', XDG_CACHE_HOME=str(base / 'cache')),
            capture_output=True, text=True, timeout=60)
        if evaluated.returncode:
            raise AssertionError(evaluated.stderr)
        cls.recipe = json.loads(evaluated.stdout)
        cls.dependencies = base / 'dependencies'
        excluded = {str(SOURCE / name) for name in cls.recipe['excluded']} | {str(SOURCE / '.git')}
        payload = base / 'source'
        shutil.copytree(SOURCE, payload, symlinks=True,
                        ignore=lambda folder, names: [name for name in names if str(Path(folder) / name) in excluded])
        script = 'set -euo pipefail\n' + STDENV + cls.recipe['installPhase'] + '\n' + cls.recipe['postFixup']
        installed = subprocess.run(['bash', '-c', script], cwd=payload, env=dict(os.environ, out=str(cls.package)),
                                   capture_output=True, text=True, timeout=120)
        if installed.returncode:
            raise AssertionError(installed.stderr)
        packaged = (cls.package / 'share/systemd/user/atmosphera.service').read_text()
        cls.units = {'home': cls.recipe['home'], 'nixos': cls.recipe['nixos'],
                     'packaged': dict(re.findall(r'^(\w+)=(.*)$', packaged, re.M))}

    def test_every_unit_publishes_the_profile_before_the_shell(self):
        for name, unit in self.units.items():
            with self.subTest(unit=name):
                step = unit.get('ExecStartPre', '')
                self.assertTrue(step.startswith('-/'), f'no startup step that may fail: {step!r}')
                run = subprocess.run(shlex.split(step[1:]), capture_output=True, text=True, timeout=10, check=True)
                option, helper, action, query_option, query = json.loads(run.stdout)
                self.assertEqual((option, action, query_option), ('-B', 'publish-profile', '--quickshell'))
                self.assertEqual(Path(helper), self.package / 'share/atmosphera/Scripts/python/src/session/session-helpers.py')
                self.assertTrue(Path(helper).is_file())
                self.assertTrue(os.access(query, os.X_OK), query)
                self.assertEqual(unit['Type'], 'exec')
                self.assertEqual(unit['ExecStart'], str(self.package / 'bin/atmosphera'))
                self.assertEqual(unit['Restart'], 'on-failure')

    def test_installed_plugins_are_listed_with_the_packaged_tools(self):
        """The lock screen finds its icon packs with nothing but the wrapper's PATH."""
        for package, tool in (('coreutils', 'cat'), ('coreutils', 'realpath'), ('gnused', 'sed')):
            link = self.dependencies / package / 'bin' / tool
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(shutil.which(tool))
        path = re.search(r'--prefix PATH : (\S+)', self.recipe['preFixup'])[1]
        helper = (SOURCE / 'Helpers/PluginInstallDirectory.js').read_text()
        script = re.search(r'const LIST_SCRIPT = `(.*?)`;', helper, re.S)[1].replace('\\${', '${').replace('\\\\', '\\')
        with TemporaryDirectory(dir=os.environ['TMPDIR']) as plugins:
            (Path(plugins) / 'pack').mkdir()
            (Path(plugins) / 'pack/manifest.json').write_text('{"id": "pack"}\n')
            listing = subprocess.run(['/bin/sh', '-c', script, 'sh', plugins, 'pack'], env={'PATH': path},
                                     capture_output=True, text=True, timeout=10, check=False)
        self.assertEqual((listing.stdout, listing.stderr), ('\n@0 flat\n {"id": "pack"}\n', ''))

    def test_license_credits_and_notices_are_installed(self):
        payload = self.package / 'share/atmosphera'
        for name in DOCUMENTS:
            with self.subTest(document=name):
                self.assertTrue((payload / name).is_file(), f'{name} is not installed')
                self.assertEqual((payload / name).read_bytes(), (SOURCE / name).read_bytes())
                for target in re.findall(r'\]\((?!https?:|#|mailto:)([^)]+)\)', (payload / name).read_text()):
                    self.assertTrue((payload / target).exists(), f'{name} refers to {target}')


if __name__ == '__main__':
    unittest.main(verbosity=2)
