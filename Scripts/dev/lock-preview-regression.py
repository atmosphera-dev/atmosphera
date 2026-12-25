#!/usr/bin/env python3
"""The lock screen preview opens from its settings button, and never locks or authenticates, VM only.

Nothing here can lock the session, suspend or power off: the lock adapter and every
program that could are recorders, and the PAM service doesn't exist.

Usage: python3 -B Scripts/dev/lock-preview-regression.py --workspace /guest/disk/fresh-run
"""
import os
import shutil

from fixture_steps import FIXTURES, check, parse_args, run_steps

GENERAL = dict(lockScreenEnabled=True, lockScreenPlugin='', externalLockCommand='fixture-lock',
               autoStartAuth=True, allowPasswordWithFprintd=True)
# Older errors in code this test only loads: the distribution logo lookup, and a
# size that is read once more while the built-in lock screen is being removed.
KNOWN = ('QML XdgIcon at @Services/System/HostService.qml',
         "LockScreenHeader.qml[189:-1]: TypeError: Cannot read property 'width' of null")
RECORDER = '#!/bin/sh\necho "${0##*/} $*" >> "$LOCK_PREVIEW_CALLS"\n'


def record_programs(folder, names):
    folder.mkdir()
    for name in names:
        (folder / name).write_text(RECORDER)
        (folder / name).chmod(0o755)
    return folder


def run(args, name, fixture, programs, general):
    calls = args.workspace / f'{name}-calls'
    calls.touch()
    receipt, _log = run_steps(args, name, fixture, dict(general=general), dict(
        PATH=f'{programs}:{os.environ["PATH"]}', LOCK_PREVIEW_CALLS=str(calls), XDG_SESSION_ID='fixture',
        ATMOSPHERA_SYSTEM_SHELL_DIR='', ATMOSPHERA_LOCKSCREEN='', ATMOSPHERA_PAM_SERVICE='atmosphera-preview-test'),
        known_errors=KNOWN)
    return receipt['passed'], calls.read_text().splitlines()


def main():
    args = parse_args(__doc__)
    programs = record_programs(args.workspace / 'bin', ('fprintd-verify', 'fixture-lock', 'systemctl', 'loginctl'))
    shutil.copy2(FIXTURES / 'locker-recorder.py', args.shell / 'Scripts/python/locker-unit.py')
    passed, seen = run(args, 'preview', 'lock-preview.qml', programs, GENERAL)
    passed &= check('no fingerprint reader and no external command', all(call.startswith('locker ') for call in seen), seen)
    buttons, _seen = run(args, 'buttons', 'lock-preview-buttons.qml', programs, dict(
        enableLockScreenCountdown=False, showSessionButtonsOnLockScreen=True, showHibernateOnLockScreen=True))
    return 0 if passed and buttons else 1


if __name__ == '__main__':
    raise SystemExit(main())
