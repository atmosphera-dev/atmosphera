"""Decide whether the distro's generated XDG unit is a competing launcher."""
import json
import os
from pathlib import Path
import subprocess

from helper_fcitx import niri_config, kdl_nodes
from helper_session import TARGET, route_for, systemd_properties


SHELL = 'atmosphera.service'
SETTINGS_QUERY = Path(__file__).resolve().parents[4] / 'Quickshell/atmosphera-settings-query/shell.qml'


def niri_shell_spawn(content):
    for name, args, _, _ in kdl_nodes(content):
        if name != 'spawn-at-startup' or not all(arg.startswith('"') for arg in args):
            continue
        command, *options = (json.loads(arg) for arg in args) if args else ('',)
        if Path(command).name in {'qs', 'quickshell'} and options in [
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


def settings_manage_fcitx(quickshell):
    """Only the explicit affirmative from the windowless SettingsStore counts."""
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen', QML_DISABLE_DISK_CACHE='1')
    try:
        result = subprocess.run([quickshell, '-p', SETTINGS_QUERY], env=env, timeout=5,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 20


def suppress_xdg_fcitx(compositor, quickshell='qs'):
    return (compositor.name == 'niri' and route_for(compositor) == 'managed'
            and (systemd_enrolls_shell() or boot_enrolls_shell(compositor))
            and settings_manage_fcitx(quickshell))
