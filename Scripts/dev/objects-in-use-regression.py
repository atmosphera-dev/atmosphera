#!/usr/bin/env python3
"""Every helper object that Helpers/ObjectsInUse.js holds is let go when it is destroyed, VM only.

Usage: python3 -B Scripts/dev/objects-in-use-regression.py --workspace /guest/disk/fresh-run
"""
from fixture_steps import parse_args, place_fixture, run_steps


def main():
    args = parse_args(__doc__)
    place_fixture(args.shell, 'HeldObjects.qml')
    receipt, _log = run_steps(args, 'objects', 'objects-in-use.qml', {})
    return 0 if receipt['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
