#!/usr/bin/env python3
"""Check that auto-hide state and readiness belong to each live bar, VM only.

Usage: python3 -B Scripts/dev/live-bar-owner-regression.py --workspace /guest/disk/fresh-run
"""
from fixture_steps import check, parse_args, run_steps

HIDDEN_BAR = dict(barType='simple', position='top', displayMode='auto_hide', autoHideDelay=500,
                  # A workspace switch would reveal the bar by itself.
                  showOnWorkspaceSwitch=False)
DOCK = dict(enabled=True, displayMode='auto_hide', dockType='floating', position='bottom')

OPEN_DOCK = dict(DOCK, displayMode='always_visible', pinnedApps=['dock-window-test'], showDockIndicator=True)


def dock_waited(args, name, bar):
    """The dock's reveal strip exists only once the dock stops waiting for the bar."""
    receipt, log = run_steps(args, name, 'live-bar-owner.qml', dict(bar=bar, dock=DOCK),
                             dict(BAR_CASE='surfaces', WAYLAND_DEBUG='client'))
    return receipt['passed'] and check(f'{name}: the dock can be revealed', '"atmosphera-dock-peek-' in log,
                                       'no dock reveal surface')


def main():
    args = parse_args(__doc__)
    results = [
        run_steps(args, 'records', 'live-bar-owner-units.qml', dict(bar=HIDDEN_BAR))[0]['passed'],
        run_steps(args, 'commands', 'live-bar-owner.qml', dict(bar=HIDDEN_BAR, dock=dict(enabled=False)))[0]['passed'],
        run_steps(args, 'mixed', 'live-bar-owner.qml',
                  dict(bar=dict(HIDDEN_BAR, displayMode='always_visible'), dock=dict(enabled=False)),
                  dict(BAR_CASE='mixed'))[0]['passed'],
        run_steps(args, 'dock-windows', 'live-bar-owner.qml', dict(bar=HIDDEN_BAR, dock=OPEN_DOCK),
                  dict(BAR_CASE='dock'))[0]['passed'],
        dock_waited(args, 'no-bar-edge', dict(HIDDEN_BAR, position='none', displayMode='always_visible')),
        dock_waited(args, 'cold-hidden-bar', HIDDEN_BAR),
    ]
    return 0 if all(results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
