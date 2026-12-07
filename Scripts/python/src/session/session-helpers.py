#!/usr/bin/env python3
"""Session-helper unit entry points and the shell's post-readiness request."""
import argparse
import os
from pathlib import Path
import sys
import subprocess

from helper_autostart import suppress_xdg_fcitx
from helper_fcitx import exec_fcitx, niri_config, reconcile_fcitx, withdraw_fcitx
from helper_session import (AdmissionError, DisplayUnavailable, compositor_peer, display_socket, helper_environment, hold_session,
                            read_request, request_admission, serialize_requests)


def allow_xdg_autostart(quickshell='qs'):
    try:
        return not suppress_xdg_fcitx(compositor_peer(display_socket()), quickshell)
    except (AdmissionError, KeyError, OSError, ValueError, subprocess.SubprocessError, niri_config.ConfigError):
        # No positive match: preserve the distro's launcher.
        return True


def exec_xremap(executable):
    env = helper_environment(read_request(), os.environ)
    config_home = Path(env.get('XDG_CONFIG_HOME') or (Path.home() / '.config'))
    config = config_home / 'xremap/atmosphera-xremap.yml'
    if config.is_file():
        os.execve(executable, [executable, '--watch=device', '--watch=config', os.fspath(config)], env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('admit', 'hold', 'fcitx-on', 'fcitx-off', 'run-fcitx', 'run-xremap', 'xdg-autostart'))
    parser.add_argument('executable', nargs='?', help='Packaged xremap executable for run-xremap')
    parser.add_argument('--niri-config', type=Path, help='Config accepted by the current niri peer')
    parser.add_argument('--quickshell', default='qs', help='Settings query executable for xdg-autostart')
    parser.add_argument('--defer-no-display', action='store_true', help='Return 3 from admit if the caller has no live display')
    args = parser.parse_args()
    action = args.action
    if (action == 'run-xremap') != bool(args.executable):
        parser.error('run-xremap requires an executable and other actions do not accept one')
    if action == 'xdg-autostart':
        return 0 if allow_xdg_autostart(args.quickshell) else 1
    try:
        if action == 'hold':
            hold_session()
        elif action == 'run-fcitx':
            exec_fcitx()
        elif action == 'run-xremap':
            exec_xremap(args.executable)
        else:
            with serialize_requests():
                if action == 'fcitx-off':
                    withdraw_fcitx()
                else:
                    requested = request_admission()
                    if action == 'fcitx-on':
                        reconcile_fcitx(requested, args.niri_config)
    except (AdmissionError, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        if action == 'admit' and args.defer_no_display and isinstance(error, DisplayUnavailable):
            return 3
        message = getattr(error, 'stderr', None) or str(error)
        print(f'Atmosphera session helpers: {message.strip()}', file=sys.stderr)
        for note in getattr(error, '__notes__', ()):
            print(note, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
