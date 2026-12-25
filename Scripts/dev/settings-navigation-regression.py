#!/usr/bin/env python3
"""Check that one request shows the Settings page it names, in both hosts, VM only.

Needs a session with two outputs.
Usage: python3 -B Scripts/dev/settings-navigation-regression.py --workspace /guest/disk/fresh-run
"""
from fixture_steps import parse_args, run_steps

# Name, settings mode, and whether the outputs have their own Settings panels.
RUNS = (('panel', 'centered', True), ('window', 'window', True), ('window-without-panels', 'window', False))


def main():
    args = parse_args(__doc__)
    passed = True
    for name, mode, panels in RUNS:
        receipt, _log = run_steps(args, name, 'settings-navigation.qml', dict(ui=dict(settingsPanelMode=mode)),
                                  env=dict(NAVIGATION_PANELS='1' if panels else '0'))
        passed = receipt['passed'] and passed
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
