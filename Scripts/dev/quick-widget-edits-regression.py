#!/usr/bin/env python3
"""Add widgets right after each other, VM only.

Usage: python3 -B Scripts/dev/quick-widget-edits-regression.py --workspace /guest/disk/fresh-run
"""
import json

from fixture_steps import parse_args, run_steps


def main():
    args = parse_args(__doc__)
    receipt, _ = run_steps(args, 'quick', 'quick-widget-edits.qml', {})
    config = args.workspace / 'quick/config/settings'
    [monitor] = json.loads((config / 'desktopWidgets.json').read_text())['monitorWidgets']
    saved = [row['tag'] for row in monitor['widgets']]
    print('saved:', saved)
    return 0 if receipt['passed'] and saved == ['first', 'second'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
