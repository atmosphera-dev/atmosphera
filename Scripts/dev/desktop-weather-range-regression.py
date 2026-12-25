#!/usr/bin/env python3
"""Check today's high and low in the desktop weather widget, VM only.

Usage: python3 -B Scripts/dev/desktop-weather-range-regression.py --workspace /guest/disk/fresh-run
"""
from fixture_steps import parse_args, run_steps


def main():
    args = parse_args(__doc__)
    receipt, _log = run_steps(args, 'range', 'desktop-weather-range.qml',
                              dict(location=dict(name='', autoLocate=False, weatherEnabled=True)))
    return 0 if receipt['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
