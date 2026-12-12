#!/usr/bin/env python3
"""Fail if a curated Quickshell config omits a local import."""
import argparse
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from locker_imports import SHARED_TREES, unresolved_imports


def check_curated_entries(source, configs):
    entries = sorted((source / 'Quickshell').glob('*/shell.qml'))
    if not entries:
        return ['No curated Quickshell source entries found']
    problems = []
    for entry in entries:
        name = entry.parent.name
        installed = [root / name for root in (configs, configs / 'atmosphera/Quickshell')
                     if (root / name / 'shell.qml').is_file()]
        if len(installed) != 1:
            problems.append(f'{name}: expected exactly one assembled shell.qml, found {len(installed)}')
            continue
        problems.extend(f'{name}/{problem}' for problem in unresolved_imports(source, installed[0], entry.parent))
    return problems


def check_assembly(source, configs):
    # Mirror the public source trees which both packaging routes install next
    # to the curated locker. Never link the private QML trees into the locker.
    shell = configs / 'atmosphera'
    shell.mkdir(parents=True)
    for name in SHARED_TREES:
        (shell / name).symlink_to(source / name, target_is_directory=True)
    subprocess.run(['bash', source / 'Scripts/bash/install-locker-configs', source, configs], check=True)
    subprocess.run(['bash', source / 'Scripts/bash/install-settings-query', source, shell], check=True)
    return check_curated_entries(source, configs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path(__file__).resolve().parents[2])
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        problems = check_assembly(args.source.resolve(), Path(folder) / 'configs')
    if problems:
        parser.exit(1, 'Missing curated QML package imports:\n' + '\n'.join(problems) + '\n')
    print('PASS curated QML package import closures')


if __name__ == '__main__':
    main()
