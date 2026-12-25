#!/usr/bin/env python3
"""Offline regression for the downloaded palette migration and its exit status."""

from copy import deepcopy
import errno
from http.client import IncompleteRead
import importlib.util
from io import BytesIO
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

from workspace_guard import require_disk_backed_paths


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'Scripts/python/src/theming/migrate-colorschemes.py'
SPEC = importlib.util.spec_from_file_location('scheme_migration', SCRIPT)
migration = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(migration)
REMOTE = json.loads((ROOT / 'Assets/ColorScheme/Noctalia-default/Noctalia-default.json').read_text())
REGISTRY = {
    'themes': [{'name': 'Old Theme', 'path': 'nested/scheme folder'},
               {'name': 'Flat', 'path': 'Flat'}],
}
SCHEME_URL = migration.RAW_BASE_URL + 'nested/scheme%20folder/Old%20Theme.json'
LOCAL = {
    'owner': {'name': 'me'},
    'dark': {'mPrimary': '#abcdef', 'terminal': {
        'normal': {'blue': '#bababa'}, 'background': '#ffffff', 'custom': 'keep'}},
    'light': {'mPrimary': '#123456', 'unrelated': 'keep'},
}


def http_error(code):
    return HTTPError(SCHEME_URL, code, 'fixture', {}, None)


class SchemeMigration(unittest.TestCase):
    def setUp(self):
        require_disk_backed_paths(os.environ.get('TMPDIR', ''))
        temp = TemporaryDirectory(dir=os.environ['TMPDIR'])
        self.addCleanup(temp.cleanup)
        self.config = Path(temp.name)
        self.registry = deepcopy(REGISTRY)
        self.remote = deepcopy(REMOTE)
        self.fetch = Mock(side_effect=self.fixture)
        self.network = patch.object(migration.urllib.request, 'urlopen',
                                    side_effect=AssertionError('live network forbidden'))
        self.network.start()
        self.addCleanup(self.network.stop)

    def fixture(self, url):
        if url == migration.REGISTRY_URL:
            return self.registry
        if url == SCHEME_URL:
            if isinstance(self.remote, Exception):
                raise self.remote
            return self.remote
        raise AssertionError(f'unexpected offline request: {url}')

    def write_scheme(self, name, data):
        directory = self.config / 'colorschemes' / name
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / (name + '.json')
        path.write_text(json.dumps(data), encoding='utf-8')
        return path

    def run_migration(self):
        if hasattr(migration, 'main'):
            return migration.main([str(self.config)], fetch_json=self.fetch)
        # Adapt the old entry point using the same responses, to demonstrate
        # the parent overwrites values before testing the new exit contract.
        def offline_open(url):
            return BytesIO(json.dumps(self.fetch(url)).encode())

        with patch.object(migration.urllib.request, 'urlopen', offline_open):
            return migration.migrate(self.config)

    def test_cli_path_preserves_authored_values_and_fills_both_variants(self):
        path = self.write_scheme('Old Theme', LOCAL)
        status = self.run_migration()
        merged = json.loads(path.read_bytes())
        self.assertEqual(merged['dark']['mPrimary'], LOCAL['dark']['mPrimary'])
        self.assertEqual(merged['light']['mPrimary'], LOCAL['light']['mPrimary'])
        self.assertEqual(merged['light']['unrelated'], 'keep')
        self.assertEqual(merged['owner'], LOCAL['owner'])
        self.assertEqual(merged['dark']['terminal']['normal']['blue'], '#bababa')
        self.assertEqual(merged['dark']['terminal']['background'], '#ffffff')
        self.assertEqual(merged['dark']['terminal']['custom'], 'keep')
        self.assertEqual(merged['light']['terminal'], REMOTE['light']['terminal'])
        self.assertEqual(migration.terminal_missing(merged), ())
        self.assertEqual(status, 0)
        self.fetch.reset_mock()
        before = path.stat().st_ino, path.read_bytes()
        self.assertEqual(self.run_migration(), 0)
        self.fetch.assert_not_called()
        self.assertEqual((path.stat().st_ino, path.read_bytes()), before)

    def test_pure_merge_never_creates_variants_or_overwrites_authored_values(self):
        authored = {'dark': {'terminal': {'normal': 'custom', 'cursor': None}}}
        original = deepcopy(authored)
        result = migration.merge_terminal(authored, REMOTE)
        self.assertEqual(authored, original)
        self.assertEqual(set(result), {'dark'})
        self.assertEqual(result['dark']['terminal']['normal'], 'custom')
        self.assertIsNone(result['dark']['terminal']['cursor'])
        self.assertEqual(result['dark']['terminal']['bright'], REMOTE['dark']['terminal']['bright'])
        self.assertEqual(migration.terminal_missing(result), ())

    def test_complete_and_flat_schemes_skip_registry(self):
        complete = self.write_scheme('Complete', REMOTE)
        flat = self.write_scheme('Flat', {'mPrimary': '#ababab'})
        malformed = self.write_scheme('Old Theme', LOCAL)
        malformed.write_bytes(b'{"dark": {}, "dark": {"mPrimary": "#abcdef"}}')
        files = [complete, flat, malformed]
        before = [path.read_bytes() for path in files]
        self.assertEqual(self.run_migration(), 0)
        self.fetch.assert_not_called()
        self.assertEqual([path.read_bytes() for path in files], before)

    def test_custom_and_http_404_are_permanent(self):
        paths = [self.write_scheme('Custom', LOCAL), self.write_scheme('Old Theme', LOCAL)]
        before = [path.read_bytes() for path in paths]
        self.remote = http_error(404)
        self.assertEqual(self.run_migration(), 0)
        self.assertEqual([path.read_bytes() for path in paths], before)
        self.assertEqual([call.args[0] for call in self.fetch.call_args_list],
                         [migration.REGISTRY_URL, SCHEME_URL])

    def test_transient_network_failures_and_http_5xx_keep_original_bytes(self):
        path = self.write_scheme('Old Theme', LOCAL)
        before = path.read_bytes()
        for error in (TimeoutError(), URLError('DNS failed'), IncompleteRead(b''), http_error(503), http_error(429)):
            with self.subTest(error=error):
                self.remote = error
                self.assertNotEqual(self.run_migration(), 0)
                self.assertEqual(path.read_bytes(), before)
        for error in (TimeoutError('registry'), http_error(429)):
            with self.subTest(registry_error=error):
                self.fetch.side_effect = error
                self.assertNotEqual(self.run_migration(), 0)
                self.assertEqual(path.read_bytes(), before)

    def test_broken_replies_stay_pending(self):
        path = self.write_scheme('Old Theme', LOCAL)
        before = path.read_bytes()
        fixture = self.config / 'fetch.json'
        good = {migration.REGISTRY_URL: {'json': REGISTRY}, SCHEME_URL: {'json': REMOTE}}
        self.fetch.side_effect = lambda url: migration.fetch_from_fixture(fixture, url)
        for url in good:
            for body in ('', '<html>maintenance</html>', '{"dark": {', '[]', '{"dark": NaN}'):
                with self.subTest(url=url, body=body):
                    fixture.write_text(json.dumps(good | {url: {'body': body}}))
                    self.assertEqual(self.run_migration(), 1)
                    self.assertEqual(path.read_bytes(), before)
        for themes in ({}, {'themes': None}, {'message': 'try later'}):
            with self.subTest(registry=themes):
                fixture.write_text(json.dumps(good | {migration.REGISTRY_URL: {'json': themes}}))
                self.assertEqual(self.run_migration(), 1)
                self.assertEqual(path.read_bytes(), before)
        fixture.write_text(json.dumps(good))
        self.assertEqual(self.run_migration(), 0)
        self.assertEqual(json.loads(path.read_bytes()), migration.merge_terminal(LOCAL, REMOTE))

    def test_answers_that_settle_a_scheme(self):
        path = self.write_scheme('Old Theme', LOCAL)
        before = path.read_bytes()
        self.remote = {'mPrimary': '#123456'}
        self.assertEqual(self.run_migration(), 0)
        self.registry = {'themes': []}
        self.assertEqual(self.run_migration(), 0)
        self.fetch.side_effect = ValueError('expected the registry HTTPS origin')
        self.assertEqual(self.run_migration(), 0)
        self.assertEqual(path.read_bytes(), before)

    def test_a_broken_body_is_told_from_a_refused_address(self):
        def answer(body, address):
            response = BytesIO(body)
            response.geturl = lambda: address
            return response

        with patch.object(migration.urllib.request, 'build_opener') as build:
            build.return_value.open.return_value = answer(b'\xff<html>', migration.REGISTRY_URL)
            self.assertEqual(migration.fetch_object(migration.fetch_from_registry, migration.REGISTRY_URL), (None, True))
            build.return_value.open.return_value = answer(b'{}', 'https://example.org/file')
            self.assertEqual(migration.fetch_object(migration.fetch_from_registry, migration.REGISTRY_URL), (None, False))

    def test_local_read_failures_stay_pending(self):
        path = self.write_scheme('Old Theme', LOCAL)
        before = path.read_bytes()
        fault = OSError(errno.EIO, 'fixture read failure')
        with patch.object(Path, 'iterdir', side_effect=fault):
            self.assertNotEqual(self.run_migration(), 0)
        with patch.object(Path, 'read_bytes', side_effect=fault):
            self.assertNotEqual(self.run_migration(), 0)
        self.fetch.assert_not_called()
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.run_migration(), 0)

    def test_failed_directory_sync_is_retried_without_rewriting_palette(self):
        path = self.write_scheme('Old Theme', LOCAL)
        fsync = os.fsync

        def sync_after_publish(fd):
            if Path(os.readlink(f'/proc/self/fd/{fd}')) == path.parent:
                if not migration.terminal_missing(json.loads(path.read_bytes())):
                    raise OSError(errno.EIO, 'fixture palette directory sync failure')
            fsync(fd)

        with patch.object(migration.os, 'fsync', side_effect=sync_after_publish):
            self.assertNotEqual(self.run_migration(), 0)
            before = path.stat().st_ino, path.read_bytes()
            self.fetch.reset_mock()
            self.assertNotEqual(self.run_migration(), 0)
        self.assertEqual(self.run_migration(), 0)
        self.assertEqual((path.stat().st_ino, path.read_bytes()), before)
        self.fetch.assert_not_called()

    def test_publish_follows_links_preserves_mode_and_retries_write_failures(self):
        path = self.write_scheme('Old Theme', LOCAL)
        destination = path.with_name('authored.json')
        before = path.read_bytes()
        path.rename(destination)
        path.symlink_to(destination.name)
        destination.chmod(0o640)
        with patch.object(migration.os, 'replace', side_effect=OSError(errno.EIO, 'fixture')):
            self.assertNotEqual(self.run_migration(), 0)
        self.assertEqual(destination.read_bytes(), before)
        self.assertCountEqual(path.parent.iterdir(), [path, destination])
        self.assertEqual(self.run_migration(), 0)
        self.assertEqual(path.readlink(), Path(destination.name))
        self.assertEqual(stat.S_IMODE(destination.stat().st_mode), 0o640)
        self.assertEqual(json.loads(destination.read_bytes()), migration.merge_terminal(LOCAL, REMOTE))

    def test_edit_while_fetching_is_preserved_and_retried(self):
        path = self.write_scheme('Old Theme', LOCAL)
        edit = {'dark': {'mPrimary': '#eeeeee'}}

        def concurrent_edit(url):
            if url == SCHEME_URL:
                path.write_text(json.dumps(edit))
            return self.fixture(url)

        self.fetch.side_effect = concurrent_edit
        self.assertEqual(self.run_migration(), 1)
        self.assertEqual(json.loads(path.read_bytes()), edit)
        self.assertEqual(list(path.parent.iterdir()), [path])

    def test_fetch_guards_https_origin_redirects_and_sets_timeout(self):
        with self.assertRaises(ValueError):
            migration.fetch_from_registry('http://raw.githubusercontent.com/bad')
        handler = migration.RegistryRedirect()
        for url in ('https://example.org/file', 'https://raw.githubusercontent.com:444/file',
                    'http://raw.githubusercontent.com/file'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                handler.redirect_request(None, None, 302, '', {}, url)
        with patch.object(migration.urllib.request, 'build_opener') as build:
            response = BytesIO(b'{"themes": []}')
            response.geturl = lambda: migration.REGISTRY_URL
            build.return_value.open.return_value = response
            self.assertEqual(migration.fetch_from_registry(migration.REGISTRY_URL), {'themes': []})
            build.return_value.open.assert_called_once_with(migration.REGISTRY_URL, timeout=15)

    def test_subprocess_exit_code_uses_offline_fixture(self):
        target = self.write_scheme('Old Theme', LOCAL)
        fixture = self.config / 'fetch.json'
        env = dict(os.environ, ATMOSPHERA_COLORSCHEME_MIGRATION_FIXTURE=str(fixture))
        responses = {migration.REGISTRY_URL: {'json': REGISTRY}, SCHEME_URL: {'status': 503}}
        fixture.write_text(json.dumps(responses))
        command = [sys.executable, '-B', str(SCRIPT), str(self.config)]
        self.assertEqual(subprocess.run(command, env=env, capture_output=True, timeout=10).returncode, 1)
        self.assertEqual(json.loads(target.read_bytes()), LOCAL)
        responses[SCHEME_URL] = {'json': REMOTE}
        fixture.write_text(json.dumps(responses))
        self.assertEqual(subprocess.run(command, env=env, capture_output=True, timeout=10).returncode, 0)
        self.assertEqual(json.loads(target.read_bytes()), migration.merge_terminal(LOCAL, REMOTE))


if __name__ == '__main__':
    unittest.main()
