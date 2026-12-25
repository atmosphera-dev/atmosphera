#!/usr/bin/env python3
"""Check that `cb` reaches one custom button of two bars, also after a rename, VM only.

Needs a Wayland session with two outputs.
Usage: python3 -B Scripts/dev/custom-button-bars-regression.py --workspace /guest/disk/fresh-run
"""
import json

from fixture_steps import parse_args, run_steps

BUTTON = dict(id='CustomButton', ipcIdentifier='alpha', textCommand='date +%N', textIntervalMs=2000000000)


def main():
    args = parse_args(__doc__)
    receipt, _log = run_steps(args, 'bars', 'custom-button-bars.qml',
                              dict(bar=dict(position='top', displayMode='always_visible',
                                            widgets=dict(left=[BUTTON], center=[], right=[]))),
                              dict(CUSTOM_BUTTON=json.dumps(BUTTON)))
    return 0 if receipt['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
