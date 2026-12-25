#!/usr/bin/env python3
"""Check that each open popup menu keeps auto-hidden bars shown on its own, VM only.

Usage: python3 -B Scripts/dev/popup-bar-demand-regression.py --workspace /guest/disk/fresh-run
"""
from fixture_steps import parse_args, run_steps


def main():
    args = parse_args(__doc__)
    bar = dict(barType='simple', position='top', displayMode='auto_hide', autoHideDelay=500)
    receipt, _log = run_steps(args, 'popups', 'popup-bar-demand.qml', dict(bar=bar))
    return 0 if receipt['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
