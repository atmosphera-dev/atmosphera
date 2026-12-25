#!/usr/bin/env python3
"""Check that the Control Center is as high as its weather card needs, VM only.

Usage: python3 -B Scripts/dev/control-center-weather-regression.py --workspace /guest/disk/fresh-run
"""
from fixture_steps import parse_args, run_steps

CARDS = [dict(id='weather-card', enabled=True), dict(id='profile-card', enabled=True)]


def main():
    args = parse_args(__doc__)
    receipt, _log = run_steps(args, 'weather', 'control-center-weather.qml',
                              dict(controlCenter=dict(cards=CARDS),
                                   location=dict(name='', autoLocate=False, weatherEnabled=True)))
    return 0 if receipt['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
