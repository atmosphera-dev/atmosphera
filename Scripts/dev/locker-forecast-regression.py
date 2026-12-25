#!/usr/bin/env python3
"""The real lock screen panel without weather, with little, and while it goes away.

Loads the panel without locking anything. Needs a Wayland session and TMPDIR inside
the assigned VM.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from fixtures.event_session import private_session
from fixtures.source_delivery import link_or_copy

from fixture_profile import without_shell_overrides


SOURCE = Path(__file__).resolve().parents[2]
CURRENT = '7°C'
EXPECTED = {'none yet': [], 'one day': [CURRENT, '20°/10°'],
            'six days': [CURRENT, '20°/10°', '21°/11°', '22°/12°', '23°/13°'],
            'gone': [], 'back': [CURRENT, '20°/10°', '21°/11°']}


def run_panel(work):
    shell = work / 'source'
    shutil.copytree(SOURCE, shell, copy_function=link_or_copy,
                    ignore=shutil.ignore_patterns('.git', '.qmlls.ini', '.envrc', '__pycache__'))
    fixture = shell / 'locker-forecast-test.qml'
    shutil.copyfile(shell / 'Scripts/dev/fixtures/locker-forecast.qml', fixture)
    for name in ('r', 'home', 'config', 'cache', 'data', 'state'):
        (work / name).mkdir(mode=0o700)
    wayland = Path(os.environ['XDG_RUNTIME_DIR']) / os.environ['WAYLAND_DISPLAY']
    environment = dict(without_shell_overrides(), HOME=str(work / 'home'), XDG_CONFIG_HOME=str(work / 'config'),
                       XDG_CACHE_HOME=str(work / 'cache'), XDG_DATA_HOME=str(work / 'data'),
                       XDG_STATE_HOME=str(work / 'state'), XDG_RUNTIME_DIR=str(work / 'r'),
                       QT_QPA_PLATFORM='wayland', WAYLAND_DISPLAY=str(wayland))
    command = private_session(work / 'r', ['timeout', '60', 'qs', '-p', str(fixture), '--no-color'])
    return subprocess.run(command, cwd=shell, env=environment, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, timeout=70)


def main():
    with TemporaryDirectory(prefix='locker-forecast-', dir=os.environ['TMPDIR']) as directory:
        result = run_panel(Path(directory))
    assert result.returncode == 0 and 'FORECAST DONE' in result.stdout, result.stdout
    lines = result.stdout.splitlines()
    problems = [line for line in lines if 'LockScreenPanel.qml' in line and 'Error' in line]
    shown = dict(json.loads(line.split('SHOWN ', 1)[1]) for line in lines if 'SHOWN ' in line)
    problems += [f'{name}: expected {rows}, shown {shown.get(name)}' for name, rows in EXPECTED.items() if shown.get(name) != rows]
    assert not problems, '\n'.join(problems)
    print('PASS lock screen forecast without, with and after weather')


if __name__ == '__main__':
    main()
