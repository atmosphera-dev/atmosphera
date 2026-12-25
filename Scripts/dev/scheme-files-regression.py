#!/usr/bin/env python3
"""Verify complete downloads and scoped deletion using only private fixtures."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fixture_profile import without_shell_overrides
from workspace_guard import require_disk_backed_paths


ROOT = Path(__file__).resolve().parents[2]
THEMING = ROOT / 'Scripts/python/src/theming'
sys.path.insert(0, str(THEMING))
HELPER = THEMING / 'scheme_files.py'
PALETTE = (ROOT / 'Assets/ColorScheme/Noctalia-default/Noctalia-default.json').read_bytes()
BASE = 'https://raw.githubusercontent.com/noctalia-dev/noctalia-colorschemes/main/'


class SchemeFiles(unittest.TestCase):
    def setUp(self):
        require_disk_backed_paths(os.environ.get('TMPDIR', ''))
        temp = TemporaryDirectory(dir=os.environ['TMPDIR'])
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.downloaded = self.root / 'downloaded'
        self.downloaded.mkdir()
        self.name = "Mine's scheme"
        self.target = self.downloaded / self.name
        self.palette = self.target / f'{self.name}.json'
        self.files = [
            {'path': self.palette.name, 'url': BASE + 'palette.json'},
            {'path': 'extras/info.json', 'url': BASE + 'info.json'},
        ]

    def helper(self, verb, name=None, **fields):
        return subprocess.run(
            [sys.executable, '-B', str(HELPER), verb],
            input=json.dumps({'root': str(self.downloaded),
                              'name': self.name if name is None else name, **fields}),
            capture_output=True, text=True, timeout=15)

    def install_existing(self):
        self.target.mkdir()
        self.palette.write_bytes(b'{"previous": true}\n')

    def test_failed_redownload_preserves_earlier_install(self):
        self.install_existing()
        original = self.palette.read_bytes()
        if not HELPER.exists():
            self.run_parent_failed_download()
        else:
            import scheme_files as files
            with self.assertRaises(OSError):
                files.install(self.downloaded, self.name, self.files, fetch=self.failed_fetch)
        self.assertTrue(self.palette.exists(), 'failed re-download removed the installed scheme')
        self.assertEqual(self.palette.read_bytes(), original)
        self.assertEqual(list(self.downloaded.glob('.atmosphera-scheme-stage-*')), [])

    def failed_fetch(self, url):
        if url == BASE + 'palette.json':
            return PALETTE
        raise OSError('fixture download failed')

    def run_parent_failed_download(self):
        # Exercise the old popup's actual downloader with failed local curl/wget.
        path = ROOT / 'Modules/Panels/Settings/Tabs/ColorScheme/SchemeDownloader.qml'
        source = path.read_text().split('  function downloadSchemeFiles', 1)[1]
        function = '  function downloadSchemeFiles' + source.split('  function isSchemeInstalled', 1)[0]
        command_dir = self.root / 'bin'
        command_dir.mkdir()
        for name in ('curl', 'wget'):
            command = command_dir / name
            command.write_text('#!/bin/sh\nexit 1\n')
            command.chmod(0o700)
        commons = self.root / 'Commons'
        commons.mkdir()
        (commons / 'Logger.qml').write_text(
            'pragma Singleton\nimport QtQuick\nQtObject {'
            'function d(a,b,c,d,e) {} function e(a,b,c) {} function w(a,b,c) {} }')
        (commons / 'I18n.qml').write_text(
            'pragma Singleton\nimport QtQuick\nQtObject { function tr(s, args) { return s; } }')
        (commons / 'ColorSchemeService.qml').write_text(
            'pragma Singleton\nimport QtQuick\nQtObject {'
            'property string downloadedSchemesDirectory: ' + json.dumps(str(self.downloaded)) + '}')
        shell = self.root / 'shell.qml'
        shell.write_text('import QtQuick\nimport Quickshell\nimport Quickshell.Io\n'
                         'import qs.Commons\nShellRoot {\n id: root\n'
                         'property bool downloading: true\n'
                         'property string downloadingScheme: ""\n'
                         'property string downloadError: ""\n'
                         'property string pendingApplyScheme: ""\n'
                         'property string lastStderrOutput: ""\n'
                         + function
                         + 'Component.onCompleted: downloadSchemeFiles("Plain", '
                         + json.dumps([{'path': 'Plain/Plain.json', 'url': BASE + 'palette.json'}])
                         + ', function () {})\nonDownloadingChanged: if (!downloading) Qt.callLater(Qt.quit)\n}')
        # Use a plain name here so the old shell quoting does not prevent its
        # cleanup branch from running; no command is allowed to reach a URL.
        plain = self.target.with_name('Plain')
        self.target.rename(plain)
        (plain / self.palette.name).rename(plain / 'Plain.json')
        runtime = self.root / 'runtime'
        runtime.mkdir(mode=0o700)
        env = dict(without_shell_overrides(), HOME=str(self.root), QT_QPA_PLATFORM='offscreen',
                   XDG_RUNTIME_DIR=str(runtime), XDG_CACHE_HOME=str(self.root / 'cache'),
                   PATH=str(command_dir) + os.pathsep + os.environ['PATH'])
        result = subprocess.run(['qs', '-p', str(shell), '--no-color'], env=env,
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        if plain.exists():
            plain.rename(self.target)
            (self.target / 'Plain.json').rename(self.palette)

    def test_install_publishes_all_members_and_can_replace_atomically(self):
        import scheme_files as files
        for old in (False, True):
            calls = []
            previous = self.palette.read_bytes() if old else None

            def fetch(url):
                calls.append(url)
                if previous is None:
                    self.assertFalse(self.target.exists())
                else:
                    self.assertEqual(self.palette.read_bytes(), previous)
                    self.assertEqual((self.target / 'extras/info.json').read_bytes(), b'{}')
                return PALETTE if url == self.files[0]['url'] else (b'[]' if old else b'{}')

            files.install(self.downloaded, self.name, self.files, fetch=fetch)
            self.assertEqual(self.palette.read_bytes(), PALETTE)
            self.assertEqual((self.target / 'extras/info.json').read_bytes(), b'[]' if old else b'{}')
            self.assertEqual(calls, [row['url'] for row in self.files])
            self.assertEqual(list(self.downloaded.glob('.atmosphera-scheme-stage-*')), [])

    def test_invalid_document_or_failed_exchange_preserves_existing_copy(self):
        import scheme_files as files
        self.install_existing()
        original = self.palette.read_bytes()
        for payload in (b'not json', b'{}', b'{"dark":[]}', b'{"dark": {"mPrimary": "#123456"}}'):
            with self.subTest(payload=payload), self.assertRaises((ValueError, KeyError)):
                files.install(self.downloaded, self.name, self.files, fetch=lambda _: payload)
            self.assertEqual(self.palette.read_bytes(), original)
        with patch.object(files, 'rename_directory', side_effect=OSError('exchange failed')):
            with self.assertRaises(OSError):
                files.install(self.downloaded, self.name, self.files, fetch=lambda _: PALETTE)
        self.assertEqual(self.palette.read_bytes(), original)

    def test_delete_unlinks_symlink_and_removes_only_named_real_directory(self):
        external = self.root / 'outside'
        external.mkdir()
        sentinel = external / 'keep'
        sentinel.write_text('outside')
        self.target.symlink_to(external, target_is_directory=True)
        self.assertEqual(self.helper('delete').returncode, 0)
        self.assertFalse(self.target.is_symlink())
        self.assertEqual(sentinel.read_text(), 'outside')
        self.install_existing()
        (self.target / 'link').symlink_to(external, target_is_directory=True)
        self.assertEqual(self.helper('delete').returncode, 0)
        self.assertFalse(self.target.exists())
        self.assertEqual(sentinel.read_text(), 'outside')
        self.assertEqual(self.helper('delete').returncode, 0)

    def test_traversal_duplicates_and_off_origin_urls_are_rejected(self):
        import scheme_files as files
        for name in ('', '.', '..', '../outside', '/absolute', 'a\\b', '.atmosphera-scheme-stage-x'):
            self.assertNotEqual(self.helper('delete', name=name).returncode, 0, name)
        for request in ([*self.files, {'path': '../outside', 'url': BASE + 'x'}],
                        [*self.files, self.files[0]],
                        [{'path': self.palette.name, 'url': 'https://example.org/palette.json'}]):
            with self.subTest(request=request):
                with self.assertRaises(ValueError):
                    files.install(self.downloaded, self.name, request,
                                  fetch=lambda _: self.fail('invalid request reached fetch'))
        self.assertFalse(self.target.exists())


if __name__ == '__main__':
    unittest.main()
