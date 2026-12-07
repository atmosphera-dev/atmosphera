#!/usr/bin/env python3
"""Exercise the managed-niri autostart decision with real SettingsStore inputs."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SOURCE / 'Scripts/python/src/session'))
from helper_autostart import suppress_xdg_fcitx
from helper_session import Compositor


class SettingsTests(unittest.TestCase):
    def setUp(self):
        work = self.enterContext(tempfile.TemporaryDirectory())
        subprocess.run(['bash', SOURCE / 'Scripts/bash/install-settings-query', SOURCE, work], check=True, timeout=10)
        self.enterContext(patch('helper_autostart.SETTINGS_QUERY', Path(work) / 'Quickshell/atmosphera-settings-query/shell.qml'))

    def test_enrolled_session_uses_effective_read_only_settings(self):
        peer = Compositor('/run/user/1000/wayland-1', 'niri', 31, 100, '/niri.service')
        cases = (
            ('fresh default', None, None, True),
            ('upgraded opt-out', {'inputMethod': {'launchFcitx5': False}}, None, False),
            ('shard opts back in', {'inputMethod': {'launchFcitx5': False}}, {'launchFcitx5': True}, True),
            ('shard opts out', {'inputMethod': {'launchFcitx5': True}}, {'launchFcitx5': False}, False),
            ('unreadable legacy', '{broken', {'launchFcitx5': True}, False),
            ('unreadable shard', {'inputMethod': {'launchFcitx5': True}}, '{broken', False),
        )
        for label, legacy, override, expected in cases:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as work:
                root = Path(work)
                for name in ('config/settings', 'cache', 'state', 'run'):
                    (root / name).mkdir(parents=True, mode=0o700)
                settings = root / 'legacy.json'
                shard = root / 'config/settings/inputMethod.json'
                for path, data in ((settings, legacy), (shard, override)):
                    if data is not None:
                        path.write_text(data if isinstance(data, str) else json.dumps(data))
                before = {p: p.read_bytes() for p in root.rglob('*') if p.is_file()}
                env = dict(HOME=work, ATMOSPHERA_CONFIG_DIR=str(root / 'config'),
                           ATMOSPHERA_SETTINGS_FILE=str(settings), ATMOSPHERA_CACHE_DIR=str(root / 'cache'),
                           ATMOSPHERA_STATE_DIR=str(root / 'state'), XDG_RUNTIME_DIR=str(root / 'run'),
                           XDG_CACHE_HOME=str(root / 'cache'), XDG_STATE_HOME=str(root / 'state'))
                with (patch.dict(os.environ, env), patch('helper_autostart.route_for', return_value='managed'),
                      patch('helper_autostart.systemd_enrolls_shell', return_value=True)):
                    allowed = not suppress_xdg_fcitx(peer)
                after = {p: p.read_bytes() for p in root.rglob('*') if p.is_file() and not p.is_relative_to(root / 'run')}
                self.assertEqual(after, before)
                self.assertEqual(allowed, not expected)


if __name__ == '__main__':
    unittest.main(verbosity=2)
