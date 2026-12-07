#!/usr/bin/env python3
"""Fail if the shared package assembler omits a local locker import."""
import argparse
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from locker_imports import SHARED_TREES, unresolved_imports


def check_assembly(source, configs):
    # Mirror the public source trees which both packaging routes install next
    # to the curated locker. Never link the private QML trees into the locker.
    shell = configs / 'atmosphera'
    shell.mkdir(parents=True)
    for name in SHARED_TREES:
        (shell / name).symlink_to(source / name, target_is_directory=True)
    subprocess.run(['bash', source / 'Scripts/bash/install-locker-configs', source, configs], check=True)
    return [problem for name in ('atmosphera-lockscreen', 'atmosphera-emergency-lock')
            for problem in unresolved_imports(source, configs / name)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path(__file__).resolve().parents[2])
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        problems = check_assembly(args.source.resolve(), Path(folder) / 'configs')
    if problems:
        parser.exit(1, 'Missing locker package imports:\n' + '\n'.join(problems) + '\n')
    print('PASS locker package import closure')


if __name__ == '__main__':
    main()
