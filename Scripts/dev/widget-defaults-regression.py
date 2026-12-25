#!/usr/bin/env python3
"""Check that widgets and their settings pages share the registry's defaults, VM only.

Usage: python3 -B Scripts/dev/widget-defaults-regression.py --workspace /guest/disk/fresh-run
"""
import os
import shutil
import subprocess

from fixture_steps import check, parse_args, place_fixture, run_steps

UNITS = ('tst_widget_setting_value.qml', 'tst_tray_items.qml')
ROWS = dict(left=[dict(id='ActiveWindow'), dict(id='Taskbar')], center=[], right=[])
# The bar's delegates look their widget up once before they have its ID.
LATE_ID = "'startsWith' of undefined"


def units_pass(shell, name):
    runner = shutil.which('qmltestrunner') or '/usr/lib/qt6/bin/qmltestrunner'
    result = subprocess.run([runner, '-input', str(place_fixture(shell, name))], timeout=60, text=True, capture_output=True,
                            env=dict(os.environ, QT_QPA_PLATFORM='offscreen'))
    return check(name, result.returncode == 0, result.stdout + result.stderr)


def main():
    args = parse_args(__doc__)
    results = [units_pass(args.shell, name) for name in UNITS]
    results.append(run_steps(args, 'widgets', 'widget-defaults.qml',
                             dict(bar=dict(position='top', widgets=ROWS), dock=dict(enabled=False, pinnedApps=['pinned'])),
                             known_errors=(LATE_ID,))[0]['passed'])
    return 0 if all(results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
