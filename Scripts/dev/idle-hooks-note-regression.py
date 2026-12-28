#!/usr/bin/env python3
"""The Idle page says when saved idle commands don't run because hooks are off, VM only.

Usage: python3 -B Scripts/dev/idle-hooks-note-regression.py --workspace /guest/disk/fresh-run
"""
from fixture_steps import parse_args, run_steps


def main():
    args = parse_args(__doc__)
    settings = dict(ui=dict(settingsPanelMode='window'), hooks=dict(enabled=False),
                    idle=dict(enabled=True, screenOffCommand='true', lockCommand='true', suspendCommand='true'))
    receipt, _log = run_steps(args, 'idle-page', 'idle-hooks-note.qml', settings)
    return 0 if receipt['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
