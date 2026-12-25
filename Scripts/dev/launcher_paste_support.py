"""Disk-backed fixture profile and deterministic image payloads for paste proofs."""
import json
import os
from pathlib import Path
import struct
import subprocess
import zlib

from fixture_resources import OwnedChild


def wait_for_ipc_target(query, target, wait, seconds):
    """Wait for registration, not the CLI's successful 'Target not found' reply."""
    return wait(lambda: ('target ' + target) in query().stdout.splitlines(), seconds)


class TargetWindow:
    """A GTK window that takes pastes. It belongs to one run and must leave with status 0."""
    def __init__(self, resources, folder, *title, seconds=180):
        self.folder = folder
        folder.mkdir()
        log = resources.open(folder / 'run.log', 'x')
        process = subprocess.Popen(
            ['timeout', '--kill-after=5', str(seconds), 'python3', '-u', '-B',
             str(Path(__file__).parent / 'fixtures/launcher-paste-target.py'), str(folder), *title],
            env=dict(os.environ, GDK_BACKEND='wayland', GTK_IM_MODULE='wayland'), stdout=log, stderr=subprocess.STDOUT)
        self._child = OwnedChild(resources, f'paste target {folder.name}', process,
                                 request=lambda: (folder / 'exit-request').write_text('exit'))

    def state(self):
        try:
            return json.loads((self.folder / 'state.json').read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            return None

    def closed(self):
        """Settle the window after the compositor closed it."""
        self._child.left()


def png(color):
    def chunk(kind, data):
        return struct.pack('!I', len(data)) + kind + data + struct.pack('!I', zlib.crc32(kind + data))
    pixels = b''.join(b'\0' + bytes(color) * 2 for _ in range(2))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!2I5B', 2, 2, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(pixels)) + chunk(b'IEND', b'')


def profile_environment(profile, source):
    for name in ('home', 'config/atmosphera', 'cache/atmosphera', 'state/atmosphera', 'data', 'tmp'):
        (profile / name).mkdir(parents=True)
    settings = json.loads((source / 'Configs/defaults.json').read_text())
    settings['settingsVersion'] = 62
    settings['general']['animationDisabled'] = True
    settings['appLauncher']['enableClipboardHistory'] = True
    (profile / 'config/atmosphera/settings.json').write_text(json.dumps(settings))
    env = dict(os.environ, HOME=str(profile / 'home'), XDG_CONFIG_HOME=str(profile / 'config'),
               XDG_CACHE_HOME=str(profile / 'cache'), XDG_STATE_HOME=str(profile / 'state'),
               XDG_DATA_HOME=str(profile / 'data'), TMPDIR=str(profile / 'tmp'),
               ATMOSPHERA_CONFIG_DIR=str(profile / 'config/atmosphera'), ATMOSPHERA_CACHE_DIR=str(profile / 'cache/atmosphera'),
               ATMOSPHERA_STATE_DIR=str(profile / 'state/atmosphera'), ATMOSPHERA_SETTINGS_FILE=str(profile / 'config/atmosphera/settings.json'))
    env.pop('QT_IM_MODULE', None)
    env.pop('GTK_IM_MODULE', None)
    return env
