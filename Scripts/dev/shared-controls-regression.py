#!/usr/bin/env python3
"""Shared control regressions with real key and pointer events; VM only.

A case is one fixtures/shared-controls/<case>.qml. Cases ending in -units check
helper functions; the others drive real controls and can run on an older source.
Every run also checks that the shell's own pages own what these controls show.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil

from presentation_harness import DEFAULT_BUDGET, check_execution_paths, run_harness, write_receipt
from qml_probe import bootstrap_fixture
from shared_control_owners import unowned

FIXTURES = Path(__file__).resolve().parent / 'fixtures/shared-controls'
STEPS = 'SharedControlSteps.qml'
CASES = sorted(path.stem for path in FIXTURES.glob('*.qml') if path.name != STEPS)
QML_ERRORS = re.compile(r'Failed to load configuration|TypeError:|ReferenceError:|SyntaxError:|is not a type'
                        r'|Binding loop|Cannot assign to non-existent property')


def private_env(work):
    """A profile of its own; the display and session runtime stay the guest's."""
    env = {key: value for key, value in os.environ.items() if not key.startswith('ATMOSPHERA_')}
    for key, leaf in (('HOME', 'home'), ('XDG_CONFIG_HOME', 'xdg-config'), ('XDG_DATA_HOME', 'data'),
                      ('XDG_CACHE_HOME', 'xdg-cache'), ('XDG_STATE_HOME', 'xdg-state'),
                      ('ATMOSPHERA_CONFIG_DIR', 'config'), ('ATMOSPHERA_CACHE_DIR', 'cache'),
                      ('ATMOSPHERA_STATE_DIR', 'state'), ('SHARED_CONTROLS_DIR', 'files')):
        (work / leaf).mkdir()
        env[key] = str(work / leaf)
    env.update(QT_QPA_PLATFORM='wayland', QT_QUICK_BACKEND='software', QT_FORCE_STDERR_LOGGING='1',
               QML_DISABLE_DISK_CACHE='1', ATMOSPHERA_UPGRADELOG_URL='http://127.0.0.1:9')
    return env


def run_case(case, shell, work, budget):
    work.mkdir()
    env = private_env(work)
    (work / 'config/settings.json').write_text('{"settingsVersion":67}\n')
    (work / 'files/journal').touch()
    seed = FIXTURES / (case + '.settings')
    if seed.is_dir():
        shutil.copytree(seed, work / 'config/settings')
    (shell / STEPS).write_text((FIXTURES / STEPS).read_text())
    probe = shell / 'shared-controls-probe.qml'
    probe.write_text(bootstrap_fixture((FIXTURES / (case + '.qml')).read_text()))
    execution = run_harness(['dbus-run-session', '--', 'qs', '--no-color', '-n', '-p', str(probe)], work, env, budget)
    log = (work / 'shell.log').read_text(errors='replace')
    steps = [json.loads(line.split('STEP|', 1)[1]) for line in log.splitlines() if 'STEP|' in line]
    errors = [line for line in log.splitlines() if QML_ERRORS.search(line)]
    receipt = dict(passed='STEPS_DONE|0' in log and bool(steps) and all(step['passed'] for step in steps)
                   and not errors, steps=steps, qml_errors=errors)
    write_receipt(work, receipt, execution)
    for step in steps:
        print('PASS' if step['passed'] else 'FAIL', case + ':', step['name'],
              '' if step['passed'] else step['error'])
    for error in errors:
        print('FAIL', case + ':', error)
    if 'STEPS_DONE|' not in log:
        print('FAIL', case + ': did not finish; see', work / 'shell.log')
    return receipt['passed']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--workspace', type=Path, required=True, help='fresh disk-backed guest directory')
    parser.add_argument('--case', action='append', choices=CASES, help='default: every case')
    parser.add_argument('--budget', type=float, default=DEFAULT_BUDGET, help='limit for each case, in seconds')
    args = parser.parse_args()
    source, workspace = args.source.resolve(), args.workspace.resolve()
    check_execution_paths(parser, workspace, source=source)
    workspace.mkdir(parents=True)
    shell = workspace / 'shell'
    shutil.copytree(source, shell, ignore=shutil.ignore_patterns('.git', '.envrc', '__pycache__'))
    kept = unowned(source)
    print(*[f'FAIL owners: {use}' for use in kept] or ['PASS owners: every page owns its value'], sep='\n')
    results = [not kept] + [run_case(case, shell, workspace / case, args.budget) for case in args.case or CASES]
    return 0 if all(results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
