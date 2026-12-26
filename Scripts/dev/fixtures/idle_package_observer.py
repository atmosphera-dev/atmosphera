"""Run an installed idle-input-protocol.py as Python would, and say what it loaded.

    python3 -B idle_package_observer.py PROBE RECEIPT

Started as a child of the packaged Quickshell by idle-nix-package-proof.py.
"""
import json
import os
from pathlib import Path
import runpy
import sys


def load_probe(probe):
    """The probe's globals. Its own directory comes first on the import path, and
    the observer's is gone, as if the probe had been started directly."""
    sys.path[0] = str(probe.parent)
    return runpy.run_path(str(probe))


def observe(probe):
    supported = load_probe(probe)['supported']()
    maps = Path('/proc/self/maps').read_text().splitlines()
    return dict(
        supported=supported,
        probe=str(probe),
        registry=str(Path(sys.modules['wayland_registry'].__file__).resolve()),
        libraries=sorted({line.split()[-1] for line in maps if 'libwayland-client.so' in line}),
        parent=str(Path('/proc', str(os.getppid()), 'exe').resolve()),
        python=sys.executable,
        library_path=os.environ.get('LD_LIBRARY_PATH', ''))


def foreign_modules(observation, package):
    """The observed Python files that are not the package's own, as {name: path}."""
    scripts = Path(package).resolve() / 'share/atmosphera/Scripts/python'
    expected = dict(probe=scripts / 'idle-input-protocol.py', registry=scripts / 'wayland_registry.py')
    return {name: observation[name] for name, path in expected.items() if observation[name] != str(path)}


def without_python_overrides(environment):
    """environment without what could put another module before the installed one."""
    return dict({name: value for name, value in environment.items() if name not in ('PYTHONPATH', 'PYTHONHOME')},
                PYTHONNOUSERSITE='1')


if __name__ == '__main__':
    observation = observe(Path(sys.argv[1]).resolve())
    Path(sys.argv[2]).write_text(json.dumps(observation, indent=2))
    sys.exit(0 if observation['supported'] else 1)
