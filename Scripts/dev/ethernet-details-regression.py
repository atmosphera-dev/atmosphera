#!/usr/bin/env python3
"""Open wired details in the real network panel and copy from them, VM only.

Usage: python3 -B Scripts/dev/ethernet-details-regression.py --workspace /guest/disk/fresh-run
"""
import os

from fixture_steps import check, parse_args, run_steps


def main():
    args = parse_args(__doc__)
    programs, copied = args.workspace / 'bin', args.workspace / 'copied'
    programs.mkdir()
    copy = programs / 'wl-copy'
    copy.write_text(f'#!/bin/sh\nprintf "%s\\n" "$1" >> "{copied}"\n')
    copy.chmod(0o755)
    # The panel shows the interfaces of the fixture, never those of this machine.
    env = dict(PATH=f'{programs}:{os.environ["PATH"]}', COPIED=str(copied),
               DBUS_SYSTEM_BUS_ADDRESS=f'unix:path={args.workspace}/no-bus')
    receipt, _ = run_steps(args, 'panel', 'ethernet-details.qml', dict(network=dict(networkPanelView='ethernet')), env)
    lines = copied.read_text().splitlines() if copied.exists() else []
    return 0 if check('the copied addresses are those of the open interface', lines == ['198.18.0.2'], lines) \
        and receipt['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
