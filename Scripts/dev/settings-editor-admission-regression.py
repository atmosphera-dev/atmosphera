#!/usr/bin/env python3
"""Hook, idle and widget editors keep unsaved input when Settings is asked to move on, VM only.

Usage: python3 -B Scripts/dev/settings-editor-admission-regression.py --workspace /guest/disk/fresh-run
"""
import json

from fixture_steps import parse_args, run_steps

# The first output of the test session
OUTPUT = 'HEADLESS-1'
CLOCK = dict(id='Clock')


def settings(output):
    return dict(
        ui=dict(settingsPanelMode='window'),
        hooks=dict(enabled=True),
        idle=dict(enabled=True, customCommands=json.dumps([dict(name='entry', timeout=60, command='', resumeCommand='')])),
        bar=dict(widgets=dict(left=[CLOCK], center=[], right=[]),
                 screenOverrides=[dict(name=output, enabled=True, widgets=dict(left=[CLOCK], center=[], right=[]))]),
        controlCenter=dict(shortcuts=dict(left=[dict(id='CustomButton')], right=[])),
        desktopWidgets=dict(enabled=False, monitorWidgets=[dict(name=output, widgets=[CLOCK])]))


def main():
    args = parse_args(__doc__)
    receipt, _log = run_steps(args, 'editors', 'settings-editor-admission.qml', settings(OUTPUT),
                              env=dict(ADMISSION_OUTPUT=OUTPUT))
    return 0 if receipt['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
