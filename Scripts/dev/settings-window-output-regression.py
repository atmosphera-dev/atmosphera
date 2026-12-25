#!/usr/bin/env python3
"""Check that settings pages use the output their window or panel is on, VM only.

Usage: python3 -B Scripts/dev/settings-window-output-regression.py --workspace /guest/disk/fresh-run
"""
from fixture_steps import parse_args, run_steps

# The About page's distribution logo lookup, which this test only loads.
LOGO_LOOKUP = 'QML XdgIcon at @Services/System/HostService.qml'


def main():
    args = parse_args(__doc__)
    receipt, _log = run_steps(args, 'settings', 'settings-window-output.qml',
                              dict(ui=dict(settingsPanelMode='window')), known_errors=(LOGO_LOOKUP,))
    return 0 if receipt['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
