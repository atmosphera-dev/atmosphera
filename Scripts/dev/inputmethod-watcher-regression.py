#!/usr/bin/env python3
"""Exercise the effective inventory and its Linux event stream together."""

import importlib.util
import json
import os
from pathlib import Path
import select
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from runpy import run_path
from unittest.mock import patch

from fixture_profile import without_shell_overrides


SOURCE = Path(__file__).resolve().parents[1] / 'python/src/inputmethod'
PROJECT = SOURCE.parents[3]
SPEC = importlib.util.spec_from_file_location('effective_binds', SOURCE / 'effective-binds.py')
INVENTORY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(INVENTORY)


class WatcherRegression(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / 'atmosphera-session.kdl').write_text(
            'include "included.kdl"\ninclude optional=true "later/nested/missing.kdl"\n')
        (self.root / 'included.kdl').write_text('')

    def snapshot(self):
        return INVENTORY.inventory('niri', self.root)['watch']

    def start(self, socket_path=None):
        command = [sys.executable, '-B', SOURCE / 'watch-binds.py']
        env = without_shell_overrides()
        if socket_path:
            command.append('--hypr')
            env.update(XDG_RUNTIME_DIR=str(self.root), HYPRLAND_INSTANCE_SIGNATURE='test')
        process = self.enterContext(subprocess.Popen(command, stdin=subprocess.PIPE,
                                                     stdout=subprocess.PIPE, bufsize=0, env=env))
        self.addCleanup(self.stop, process)
        self.receive(process, 'ready')
        return process

    def stop(self, process):
        if not process.stdin.closed:
            process.stdin.close()
        try:
            self.assertEqual(process.wait(timeout=5), 0)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            raise

    def receive(self, process, expected):
        self.assertTrue(select.select([process.stdout], [], [], 5)[0], f'missing {expected} event')
        self.assertEqual(json.loads(process.stdout.readline()), {'event': expected})

    def update(self, process, targets):
        process.stdin.write(json.dumps(targets).encode() + b'\n')
        self.receive(process, 'watching')

    def test_inventory_reports_resolved_missing_and_generated_files(self):
        targets = self.snapshot()
        for name in ('atmosphera-session.kdl', 'included.kdl', 'later/nested/missing.kdl',
                     'atmosphera-input.kdl'):
            self.assertIn(str(self.root / name), targets['files'])
        self.assertIn(str(self.root), targets['dirs'])

    def test_edit_create_and_replace_update_inventory(self):
        process = self.start()
        self.update(process, self.snapshot())
        included = self.root / 'included.kdl'
        included.write_text('binds { Alt+A { spawn "external"; }; }\n')
        self.receive(process, 'changed')
        self.assertIn('Alt+a', INVENTORY.inventory('niri', self.root)['owners'])
        self.update(process, self.snapshot())

        missing = self.root / 'later/nested/missing.kdl'
        missing.parent.mkdir(parents=True)
        missing.write_text('binds { Alt+B { spawn "external"; }; }\n')
        self.receive(process, 'changed')
        self.assertIn('Alt+b', INVENTORY.inventory('niri', self.root)['owners'])
        self.update(process, self.snapshot())

        replacement = missing.with_suffix('.new')
        replacement.write_text('binds { Alt+C { spawn "external"; }; }\n')
        os.replace(replacement, missing)
        self.receive(process, 'changed')
        owners = INVENTORY.inventory('niri', self.root)['owners']
        self.assertNotIn('Alt+b', owners)
        self.assertIn('Alt+c', owners)

    def test_new_glob_directory_is_discovered(self):
        config = self.root / 'hyprland.conf'
        config.write_text('source = ./parts/*/binds*.conf\n')
        scan = INVENTORY.Inventory()
        scan.conf(config, 'hypr')
        process = self.start()
        self.update(process, INVENTORY.collect_watch_targets(scan))

        added = self.root / 'parts/group/binds01.conf'
        added.parent.mkdir(parents=True)
        added.write_text('bind = ALT, B, exec, external\n')
        self.receive(process, 'changed')
        scan = INVENTORY.Inventory()
        scan.conf(config, 'hypr')
        self.assertEqual(scan.entries[0]['combo'], 'Alt+b')
        self.assertIn(str(added.parent), INVENTORY.collect_watch_targets(scan)['dirs'])
        self.update(process, INVENTORY.collect_watch_targets(scan))
        added.with_name('binds02.conf').write_text('bind = ALT, C, exec, external\n')
        self.receive(process, 'changed')
        scan = INVENTORY.Inventory()
        scan.conf(config, 'hypr')
        self.assertEqual([entry['combo'] for entry in scan.entries], ['Alt+b', 'Alt+c'])

    def test_scan_to_watch_gap_is_reconciled(self):
        targets = self.snapshot()
        (self.root / 'included.kdl').write_text('binds { Alt+D { spawn "external"; }; }\n')
        process = self.start()
        self.update(process, targets)
        self.receive(process, 'changed')

    def test_symlink_retarget_during_observation_is_reconciled(self):
        before = self.root / 'before.kdl'
        after = self.root / 'after.kdl'
        before.touch()
        after.touch()
        alias = self.root / 'alias.kdl'
        alias.symlink_to(before)
        original_resolve = Path.resolve

        def retarget(path, *args, **kwargs):
            result = original_resolve(path, *args, **kwargs)
            if path == alias and result == before:
                alias.unlink()
                alias.symlink_to(after)
            return result

        scan = INVENTORY.Inventory()
        with patch.object(Path, 'resolve', retarget):
            self.assertEqual(scan.observe_file(alias), before)
        process = self.start()
        self.update(process, INVENTORY.collect_watch_targets(scan))
        self.receive(process, 'changed')

    def test_intermediate_symlink_retarget_invalidates(self):
        config = self.root / 'atmosphera-session.kdl'
        config.write_text('include "alias.kdl"\n')
        for name in ('v1', 'v2'):
            folder = self.root / name
            folder.mkdir()
            (folder / 'included.kdl').touch()
        (self.root / 'current').symlink_to('v1')
        (self.root / 'alias.kdl').symlink_to('current/included.kdl')
        process = self.start()
        self.update(process, self.snapshot())
        replacement = self.root / 'replacement'
        replacement.symlink_to('v2')
        replacement.replace(self.root / 'current')
        self.receive(process, 'changed')

    def test_queue_overflow_invalidates_even_without_a_watched_name(self):
        module = run_path(str(SOURCE.parent / 'path_watch.py'))
        overflow = struct.pack('iIII', -1, module['IN_Q_OVERFLOW'], 0, 0)
        self.assertTrue(module['relevant_event'](overflow, {}))

    def test_reload_and_eof(self):
        path = self.root / 'hypr/test/.socket2.sock'
        path.parent.mkdir(parents=True)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
            server.bind(str(path))
            server.listen()
            process = self.start(path)
            server.settimeout(5)
            conn, _ = server.accept()
            with conn:
                conn.sendall(b'workspace>>configreloaded\nconfig')
                conn.sendall(b'reloaded>>\n')
                self.receive(process, 'changed')
                self.stop(process)

    def test_idle_and_unrelated_neighbor_do_not_emit_changes(self):
        process = self.start()
        self.update(process, self.snapshot())
        (self.root / 'unrelated').write_text('ignored')
        # This is an observation window, not a deadline for work to complete.
        self.assertFalse(select.select([process.stdout], [], [], 2)[0])


class ShellRegression(unittest.TestCase):
    def report(self, log, text, process):
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline and process.poll() is None:
            if text in log.read_text():
                return
            time.sleep(0.04)
        self.fail(f'missing consumer report {text!r}\n{log.read_text()[-3000:]}')

    def test_qml_consumer_updates_and_stays_idle(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shell = root / 'shell'
        shutil.copytree(PROJECT, shell, symlinks=True,
                        ignore=shutil.ignore_patterns('.git', '.qmlls.ini', '.envrc', '__pycache__'))
        probe = shell / 'inputmethod-watcher.qml'
        probe.write_text((PROJECT / 'Scripts/dev/fixtures/inputmethod-watcher.qml').read_text())
        for name in ('runtime', 'cache', 'config/niri', 'config/atmosphera', 'data', 'state', 'bin'):
            (root / name).mkdir(parents=True, mode=0o700)
        settings = json.loads((PROJECT / 'Configs/defaults.json').read_text())
        settings['inputMethod']['legacyI18nChecked'] = True
        (root / 'config/atmosphera/settings.json').write_text(json.dumps(settings))
        config = root / 'config/niri'
        (config / 'atmosphera-session.kdl').write_text(
            'include "include.kdl"\ninclude optional=true "new/extra.kdl"\n')
        included = config / 'include.kdl'
        included.write_text('binds { Alt+A { spawn "initial"; }; }\n')
        scans = root / 'scans'
        scans.touch()
        python = root / 'bin/python3'
        python.write_text(
            '#!/bin/sh\n'
            'case "${2-}" in */inputmethod/effective-binds.py)\n'
            '  printf "scan\\n" >> "$SCAN_LOG"\n'
            '  if [ ! -e "$SCAN_LOG.failed" ]; then touch "$SCAN_LOG.failed"; exit 1; fi\n'
            '  if [ ! -e "$SCAN_LOG.read-only" ]; then\n'
            '    touch "$SCAN_LOG.read-only"\n'
            '    printf \'%s\\n\' \'{"writable":false,"owners":{},"unknown":"test probe unavailable"}\'\n'
            '    exit 0\n'
            '  fi;;\n'
            'esac\n'
            'exec /usr/bin/python3 "$@"\n')
        python.chmod(0o700)
        env = dict(without_shell_overrides(), SCAN_LOG=str(scans), PATH=f'{root}/bin:{os.environ["PATH"]}',
                   XDG_RUNTIME_DIR=str(root / 'runtime'), XDG_CONFIG_HOME=str(root / 'config'),
                   XDG_CACHE_HOME=str(root / 'cache'), XDG_DATA_HOME=str(root / 'data'),
                   XDG_STATE_HOME=str(root / 'state'), NIRI_SOCKET=str(root / 'absent-niri'),
                   XDG_CURRENT_DESKTOP='niri',
                   DBUS_SESSION_BUS_ADDRESS=f'unix:path={root}/absent-session',
                   DBUS_SYSTEM_BUS_ADDRESS=f'unix:path={root}/absent-system',
                   QT_QPA_PLATFORM='wayland')
        env.pop('LABWC_PID', None)
        if not Path(env.get('WAYLAND_DISPLAY', 'wayland-0')).is_absolute():
            env['WAYLAND_DISPLAY'] = str(Path(os.environ['XDG_RUNTIME_DIR']) / env.get('WAYLAND_DISPLAY', 'wayland-0'))
        log = root / 'qml.log'
        with log.open('wb') as output:
            process = subprocess.Popen(['qs', '--no-color', '-p', probe], env=env,
                                       stdout=output, stderr=subprocess.STDOUT)
        try:
            self.report(log, 'BIND-WATCH: Alt+A', process)
            included.write_text('binds { Alt+B { spawn "edited"; }; }\n')
            self.report(log, 'BIND-WATCH: Alt+B', process)
            extra = config / 'new/extra.kdl'
            extra.parent.mkdir()
            extra.write_text('binds { Alt+C { spawn "created"; }; }\n')
            self.report(log, 'BIND-WATCH: Alt+C', process)
            before = scans.read_text()
            self.assertGreaterEqual(len(before.splitlines()), 5)
            # Longer than the former 1.5 s interval to count actual execs at
            # rest; no assertion depends on how quickly a refresh completes.
            time.sleep(2)
            self.assertEqual(scans.read_text(), before, log.read_text()[-1500:])
            self.assertIsNone(process.poll())
        finally:
            if process.poll() is None:
                stopped = subprocess.run(['qs', 'kill', '-p', probe], env=env,
                                         capture_output=True, timeout=5)
                if stopped.returncode:
                    process.terminate()
                process.wait(timeout=6)


if __name__ == '__main__':
    unittest.main(verbosity=2)
