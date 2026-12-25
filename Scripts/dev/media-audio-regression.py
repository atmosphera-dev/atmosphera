#!/usr/bin/env python3
"""Spectrum demand, player choice, seeking and per-stream audio state; VM only.

A case is one fixtures/media-audio/<case>.qml. Cases ending in -units check
helpers; the others drive the real card and services and can run on an older
source. MediaService sees the players the fixture puts in FixturePlayers.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil

from presentation_harness import add_execution_arguments, check_execution_paths, run_harness, write_receipt
from qml_probe import bootstrap_fixture

FIXTURES = Path(__file__).resolve().parent / 'fixtures/media-audio'
STEPS = FIXTURES.parent / 'shared-controls/SharedControlSteps.qml'
CASES = sorted(path.stem for path in FIXTURES.glob('*.qml'))
QML_ERRORS = re.compile(r'Failed to load configuration|TypeError:|ReferenceError:|SyntaxError:|is not a type'
                        r'|Binding loop|Cannot assign to non-existent property')
PLAYERS = '''pragma Singleton
import QtQuick
QtObject { property QtObject players: QtObject { property var values: [] } }
'''


def private_env(work):
    """A profile of its own; the display and session runtime stay the guest's."""
    env = {key: value for key, value in os.environ.items() if not key.startswith('ATMOSPHERA_')}
    for key, leaf in (('HOME', 'home'), ('XDG_CONFIG_HOME', 'xdg-config'), ('XDG_DATA_HOME', 'data'),
                      ('XDG_CACHE_HOME', 'xdg-cache'), ('XDG_STATE_HOME', 'xdg-state'),
                      ('ATMOSPHERA_CONFIG_DIR', 'config'), ('ATMOSPHERA_CACHE_DIR', 'cache'),
                      ('ATMOSPHERA_STATE_DIR', 'state')):
        (work / leaf).mkdir()
        env[key] = str(work / leaf)
    env.update(QT_QPA_PLATFORM='wayland', QT_QUICK_BACKEND='software', QT_FORCE_STDERR_LOGGING='1',
               QML_DISABLE_DISK_CACHE='1', ATMOSPHERA_UPGRADELOG_URL='http://127.0.0.1:9')
    return env


def prepare_shell(source, shell):
    shutil.copytree(source, shell, ignore=shutil.ignore_patterns('.git', '.envrc', '__pycache__'))
    service = shell / 'Services/Media/MediaService.qml'
    text = service.read_text()
    if 'Mpris.players' not in text:
        raise SystemExit('MediaService no longer reads Mpris.players; review this fixture')
    service.write_text(text.replace('Mpris.players', 'FixturePlayers.players'))
    (shell / 'Commons/FixturePlayers.qml').write_text(PLAYERS)
    shutil.copyfile(STEPS, shell / STEPS.name)


def run_case(case, shell, work, budget):
    work.mkdir()
    env = private_env(work)
    (work / 'config/settings.json').write_text('{"settingsVersion":67}\n')
    probe = shell / 'media-audio-probe.qml'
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
    add_execution_arguments(parser)
    args = parser.parse_args()
    source, workspace = args.source.resolve(), args.workspace.resolve()
    check_execution_paths(parser, workspace, source=source)
    workspace.mkdir(parents=True)
    shell = workspace / 'shell'
    prepare_shell(source, shell)
    results = [run_case(case, shell, workspace / case, args.budget) for case in args.case or CASES]
    return 0 if all(results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
