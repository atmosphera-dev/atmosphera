#!/usr/bin/env python3
"""Check NInputGuard's focus behavior and that it works from creation to destruction, VM only.

Usage: python3 -B Scripts/dev/input-guard-lifetime-regression.py --workspace /guest/disk/fresh-run
"""
from fixture_steps import parse_args, run_steps

# The second run splits every garbage collection into many small steps.
RUNS = (('default', {}), ('small-collection-steps', dict(QV4_GC_TIMELIMIT='1')))


def main():
    args = parse_args(__doc__)
    passed = True
    for name, env in RUNS:
        receipt, _log = run_steps(args, name, 'input-guard-lifetime.qml', {}, env=env)
        passed = receipt['passed'] and passed
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
