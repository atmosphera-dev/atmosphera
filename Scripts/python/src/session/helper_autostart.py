"""Decide whether the distro's generated XDG unit is a competing launcher."""
import json
import os
from pathlib import Path
import subprocess

from helper_fcitx import niri_config, kdl_nodes
from helper_session import (TARGET, ProfileUnavailable, Request, request_path, route_for,
                            session_profile, systemd_properties)
import ctypes
import select
import time


SHELL = 'atmosphera.service'
SETTINGS_QUERY = Path(__file__).resolve().parents[4] / 'Quickshell/atmosphera-settings-query/shell.qml'
PROFILE_MARKER = 'ATMOSPHERA_HELPER_PROFILE:'


def resolve_settings_paths(quickshell):
    """Ask the shell's SettingsPaths singleton in this unit's launch environment."""
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen', QML_DISABLE_DISK_CACHE='1', ATMOSPHERA_QUERY_PROFILE='1')
    result = subprocess.run([quickshell, '-p', SETTINGS_QUERY, '--no-color'], env=env, timeout=5,
                            stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True)
    reports = [line.split(PROFILE_MARKER, 1)[1] for line in (result.stdout + result.stderr).split('\n')
               if PROFILE_MARKER in line]
    if len(reports) != 1:
        raise ProfileUnavailable('SettingsPaths did not resolve the shell profile')
    return json.loads(reports[0])


def niri_shell_spawn(content):
    for name, args, _, _ in kdl_nodes(content):
        if name != 'spawn-at-startup' or not all(arg.startswith('"') for arg in args):
            continue
        command, *options = (json.loads(arg) for arg in args) if args else ('',)
        executable = Path(command).name
        if executable in {'atmosphera', 'atmosphera-launch'} and options in ([], ['run'], ['shell']):
            return True
        if executable in {'qs', 'quickshell'} and options in [
                ['-n', '-c', 'atmosphera'], ['-c', 'atmosphera']]:
            return True
    return False


def boot_enrolls_shell(compositor):
    home = Path(os.environ.get('XDG_CONFIG_HOME') or (Path.home() / '.config'))
    boot = niri_config.boot_config(compositor.pid, home / 'niri/config.kdl')
    if not boot:
        return False
    includes = {}
    niri_config.scan_includes(boot, home / 'niri/.atmosphera-input-conflict-scan', includes)
    return any(content is not None and niri_shell_spawn(content.decode('utf-8')) for content in includes.values())


def systemd_enrolls_shell():
    if systemd_properties(SHELL, 'LoadState').get('LoadState') != 'loaded':
        return False
    for unit in ('niri.service', TARGET):
        requirements = systemd_properties(unit, 'Wants', 'Requires')
        if any(SHELL in value.split() for value in requirements.values()):
            return True
    return False


def settings_manage_fcitx(quickshell, profile):
    """Only the explicit affirmative from the windowless SettingsStore counts."""
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen', QML_DISABLE_DISK_CACHE='1',
               ATMOSPHERA_QUERY_PROFILE='0', ATMOSPHERA_QUERY_SETTINGS_FILE=profile.paths.settings_file,
               ATMOSPHERA_QUERY_OVERRIDES_DIR=profile.paths.overrides_dir)
    try:
        result = subprocess.run([quickshell, '-p', SETTINGS_QUERY], env=env, timeout=5,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 20


def wait_for_boot_profile(expected, timeout=5):
    """Only KDL-spawned shells lack an orderable systemd start job."""
    libc = ctypes.CDLL(None, use_errno=True)
    fd = libc.inotify_init1(os.O_CLOEXEC | os.O_NONBLOCK)
    if fd < 0:
        raise OSError(ctypes.get_errno(), 'Cannot watch the session profile')
    try:
        # Watch atomic renames into the runtime directory, not an inode that
        # may not exist yet. Watch first, then read, to avoid missing a publish.
        if libc.inotify_add_watch(fd, os.fsencode(request_path().parent), 0x80) < 0:  # IN_MOVED_TO
            raise OSError(ctypes.get_errno(), 'Cannot watch the session profile directory')
        deadline = time.monotonic() + timeout
        while True:
            try:
                return session_profile(expected)
            except ProfileUnavailable:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not select.select([fd], [], [], remaining)[0]:
                    raise
                os.read(fd, 65536)
    finally:
        os.close(fd)


def suppress_xdg_fcitx(compositor, quickshell='qs'):
    if compositor.name != 'niri' or route_for(compositor) != 'managed':
        return False
    expected = Request(compositor, 'managed')
    if systemd_enrolls_shell():
        profile = session_profile(expected)
    elif boot_enrolls_shell(compositor):
        profile = wait_for_boot_profile(expected)
    else:
        return False
    return settings_manage_fcitx(quickshell, profile) and session_profile(expected) == profile
