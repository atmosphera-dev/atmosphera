#!/usr/bin/env python3
"""Session-helper unit entry points and the shell's post-readiness request."""
import argparse
import json
import os
from pathlib import Path
import sys
import subprocess

from helper_autostart import resolve_settings_paths, suppress_xdg_fcitx
from helper_fcitx import bus_call, exec_fcitx, niri_config, reconcile_fcitx, withdraw_fcitx
from helper_session import (LIFETIME, AdmissionError, DisplayUnavailable, ProfileMissing, ProfileUnavailable, call, caller_request,
                            compositor_peer, display_socket, helper_environment, hold_session, request_admission, serialize_requests,
                            session_profile, systemd_properties, validate_request)


def allow_xdg_autostart(quickshell='qs'):
    try:
        return not suppress_xdg_fcitx(compositor_peer(display_socket()), quickshell)
    except (AdmissionError, KeyError, OSError, ValueError, subprocess.SubprocessError, niri_config.ConfigError):
        # No positive match: preserve the distro's launcher.
        return True


def xremap_configs(profile):
    """The deployed maps for this session: the shared ones, and on niri its own too. Empty without the shared ones."""
    directory = Path(profile.paths.config_home) / 'xremap'
    shared, niri = directory / 'atmosphera-xremap.yml', directory / 'atmosphera-xremap-niri.yml'
    if not shared.is_file():
        return []
    return [shared, niri] if profile.request.compositor.name == 'niri' and niri.is_file() else [shared]


def exec_xremap(executable):
    profile = session_profile()
    env = helper_environment(profile, os.environ)
    configs = xremap_configs(profile)
    if configs:
        os.execve(executable, [executable, '--watch=device', '--watch=config', *map(os.fspath, configs)], env)


def run_bindings_apply(command):
    # Pin before acquiring the lock: a blocked call must not rebind to the
    # singleton's next owner. A TTY may refresh only a profile already live
    # when it entered (and never starts a helper).
    try:
        expected = caller_request()
        mode = 'graphical'
    except (DisplayUnavailable, KeyError):
        if os.environ.get('WAYLAND_DISPLAY') or os.environ.get('WAYLAND_SOCKET'):
            raise
        mode = 'tty'
        expected = None
    if mode == 'tty':
        try:
            expected = session_profile().request
        except ProfileUnavailable:
            pass

    with serialize_requests():
        env = dict(os.environ)
        if expected is None:
            mode = 'offline'
        else:
            try:
                profile = session_profile(expected)
            except ProfileMissing:
                if mode != 'graphical' or systemd_properties(LIFETIME, 'ActiveState')['ActiveState'] not in {'inactive', 'failed'}:
                    raise
                validate_request(expected)
                mode = 'offline'
            else:
                env.update(ATMOSPHERA_APPLY_CONFIG_HOME=profile.paths.config_home,
                           ATMOSPHERA_APPLY_SETTINGS_FILE=profile.paths.settings_file,
                           ATMOSPHERA_APPLY_OVERRIDES_DIR=profile.paths.overrides_dir)
                if mode == 'graphical':
                    call('systemctl', '--user', 'start', LIFETIME)
                session_profile(expected)
        return subprocess.run(command, env=dict(env, ATMOSPHERA_APPLY_MODE=mode), timeout=120).returncode


def main():
    if sys.argv[1:2] == ['apply-bindings']:
        try:
            return run_bindings_apply(sys.argv[2:])
        except (AdmissionError, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
            print(f'Atmosphera bindings apply: {error}', file=sys.stderr)
            return 1
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('publish-profile', 'admit', 'hold', 'fcitx-on', 'fcitx-off',
                                           'run-fcitx', 'run-xremap', 'xdg-autostart'))
    parser.add_argument('executable', nargs='?', help='Packaged xremap executable for run-xremap')
    parser.add_argument('--niri-config', type=Path, help='Config accepted by the current niri peer')
    parser.add_argument('--quickshell', default='qs', help='Settings query executable for xdg-autostart')
    parser.add_argument('--profile', type=json.loads, help='Paths resolved by the elected shell')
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
        elif action == 'publish-profile':
            paths = resolve_settings_paths(args.quickshell)
            with serialize_requests():
                if not bus_call('NameHasOwner', 's', 'app.atmosphera.Shell')[0]:
                    request_admission(paths, start=False)
        else:
            with serialize_requests():
                profile = request_admission(args.profile, start=action != 'fcitx-off')
                if action == 'fcitx-off':
                    withdraw_fcitx()
                elif action == 'fcitx-on':
                    reconcile_fcitx(profile, args.niri_config)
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
