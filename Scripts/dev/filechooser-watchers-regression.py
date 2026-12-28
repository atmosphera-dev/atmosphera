#!/usr/bin/env python3
"""Observe the real places data and mountinfo reloads in a private shell."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

from fixture_profile import without_shell_overrides


SOURCE = Path(__file__).resolve().parents[2]
MARKER = 'PLACES-WATCH: '


class FileChooserWatches(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.log = self.root / 'shell.log'
        self.trace = self.root / 'strace.log'

    def wait_for(self, predicate, label):
        deadline = time.monotonic() + 60  # strace slows the shell's start down a lot
        while time.monotonic() < deadline and self.process.poll() is None:
            if predicate():
                return
            time.sleep(0.04)
        self.fail(f'{label}: {self.log.read_text()[-2600:]}')

    def snapshot(self):
        for line in reversed(self.log.read_text().splitlines()):
            if MARKER in line:
                return json.loads(line.split(MARKER, 1)[1])
        return {}

    def scan_count(self):
        # PATH decides where it is found, and the folders tried before that show up too.
        return sum('/python3", ' in line and 'import datetime, json, os, pathlib' in line and 'ENOENT' not in line
                   for line in self.trace.read_text().splitlines())

    def mount_count(self):
        return self.trace.read_text().count('openat(AT_FDCWD, "/proc/self/mountinfo"')

    def ipc(self, *args):
        result = subprocess.run(['qs', 'ipc', '-p', self.probe, 'call', 'fileWatchTest', *args],
                                env=self.env, capture_output=True, text=True, check=True, timeout=8)
        return result.stdout.strip()

    def stop(self):
        if self.process.poll() is not None:
            return
        result = subprocess.run(['qs', 'kill', '-p', self.probe], env=self.env,
                                capture_output=True, timeout=30)
        if result.returncode and self.process.poll() is None:
            self.process.terminate()
        self.process.wait(timeout=30)

    def test_places_and_mount_invalidation(self):
        shell = self.root / 'shell'
        shutil.copytree(SOURCE, shell, symlinks=True,
                        ignore=shutil.ignore_patterns('.git', '.envrc', '.qmlls.ini', '__pycache__'))
        self.probe = shell / 'filechooser-watchers.qml'
        self.probe.write_text((SOURCE / 'Scripts/dev/fixtures/filechooser-watchers.qml').read_text())
        for folder in ('home', 'runtime', 'config/gtk-3.0', 'state', 'cache', 'data', 'docs', 'fav', 'new-fav'):
            (self.root / folder).mkdir(parents=True, mode=0o700)
        docs = self.root / 'docs'
        (self.root / 'config/user-dirs.dirs').write_text(f'XDG_DOCUMENTS_DIR="{docs}"\n')
        bookmarks = self.root / 'config/gtk-3.0/bookmarks'
        bookmarks.write_text(f'{(self.root / "fav").as_uri()} Initial\n')
        display = Path(os.environ.get('WAYLAND_DISPLAY', 'wayland-0'))
        if not display.is_absolute():
            display = Path(os.environ['XDG_RUNTIME_DIR']) / display
        self.env = dict(without_shell_overrides(), HOME=str(self.root / 'home'), XDG_RUNTIME_DIR=str(self.root / 'runtime'),
                        WAYLAND_DISPLAY=str(display),
                        XDG_CONFIG_HOME=str(self.root / 'config'), XDG_CACHE_HOME=str(self.root / 'cache'),
                        XDG_STATE_HOME=str(self.root / 'state'), XDG_DATA_HOME=str(self.root / 'data/share'),
                        DBUS_SESSION_BUS_ADDRESS=f'unix:path={self.root}/absent-session',
                        DBUS_SYSTEM_BUS_ADDRESS=f'unix:path={self.root}/absent-system',
                        QT_QPA_PLATFORM='wayland')
        with self.log.open('wb') as log:
            self.process = subprocess.Popen(
                ['strace', '-f', '-s', '16384', '-e', 'trace=execve,openat', '-o', self.trace,
                 'qs', '--no-color', '-p', self.probe],
                env=self.env, stdout=log, stderr=subprocess.STDOUT)
        self.addCleanup(self.stop)
        self.wait_for(lambda: self.snapshot().get('xdg', {}).get('DOCUMENTS') == str(docs)
                      and any(f['name'] == 'Initial' for f in self.snapshot().get('favorites', [])),
                      'startup snapshot before any browser')
        self.wait_for(lambda: self.mount_count() > 0, 'initial mountinfo load')
        self.assertIn(str(docs), [p['path'] for p in self.snapshot()['places']])

        replacement = bookmarks.with_suffix('.new')
        replacement.write_text(f'{(self.root / "new-fav").as_uri()} Replaced\n')
        replacement.replace(bookmarks)
        self.wait_for(lambda: any(f['name'] == 'Replaced' for f in self.snapshot()['favorites']),
                      'atomic bookmarks replacement')

        recent = docs / 'new.txt'
        recent.touch()
        xbel = self.root / 'data/share/recently-used.xbel'
        xbel.parent.mkdir()
        xbel.write_text(f'<xbel><bookmark href="{recent.as_uri()}"/></xbel>\n')
        self.wait_for(lambda: any(f['path'] == str(recent) for f in self.snapshot()['recent']),
                      'recent file created under a missing directory')

        scans, mounts = self.scan_count(), self.mount_count()
        self.assertGreaterEqual(scans, 3)
        time.sleep(11)  # Observe across the former poll period.
        self.assertEqual(self.scan_count(), scans, 'idle places scans')
        self.assertEqual(self.mount_count(), mounts, 'idle mountinfo opens')
        self.ipc('volumeNotice')
        self.wait_for(lambda: self.mount_count() > mounts, 'volume signal reloads mountinfo')
        mounts = self.mount_count()
        self.ipc('browse', str(docs))
        self.wait_for(lambda: self.mount_count() > mounts, 'browser initialization reloads mountinfo')
        self.wait_for(lambda: self.ipc('openFolder') == str(docs), 'browser opens the first folder')
        mounts = self.mount_count()
        self.ipc('browse', str(self.root / 'fav'))
        self.wait_for(lambda: self.mount_count() > mounts, 'browser navigation reloads mountinfo')
        self.wait_for(lambda: self.ipc('openFolder') == str(self.root / 'fav'), 'browser opens the next folder')


if __name__ == '__main__':
    unittest.main(verbosity=2)
