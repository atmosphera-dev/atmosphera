#!/usr/bin/env python3
"""Original wallpaper publication tests. Run inside the project test VM."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python/src'))
from images.retention import publish

PYTHON_SRC = Path(__file__).resolve().parents[1] / 'python/src'


class DownloadRetentionTests(unittest.TestCase):
    def setUp(self):
        workspace = self.enterContext(TemporaryDirectory())
        self.directory = Path(workspace) / 'wallpapers'
        self.packet = dict(source='data:image/png,%01%02%03', format='png',
                           directory=str(self.directory))

    def retain(self, **overrides):
        return publish(self.packet | overrides, None, None, None)

    def test_unnamed_retention_remains_content_addressed(self):
        digest = hashlib.sha256(b'\x01\x02\x03').hexdigest()
        self.assertEqual(self.retain(), dict(originalPath=str(self.directory / f'atmosphera-{digest}.png'),
                                             originalFormat='png', contentSha256=digest))

    def test_named_retention_preserves_bytes_and_reuses_exact_match(self):
        leaf = self.directory / 'My Picture.png'
        result = self.retain(fileName=leaf.name)
        self.assertEqual(result['originalPath'], str(leaf))
        self.assertEqual(leaf.read_bytes(), b'\x01\x02\x03')
        inode = leaf.stat().st_ino
        self.assertEqual(self.retain(fileName=leaf.name), result)
        self.assertEqual(leaf.stat().st_ino, inode)
        self.assertEqual(list(self.directory.iterdir()), [leaf])

    def test_named_retention_does_not_replace_existing_files_or_links(self):
        self.directory.mkdir()
        existing = self.directory / 'existing.png'
        existing.write_bytes(b'old')
        alias = self.directory / 'alias.png'
        alias.symlink_to(existing)
        for leaf in (existing, alias):
            with self.subTest(leaf=leaf), self.assertRaises(OSError):
                self.retain(fileName=leaf.name)
        self.assertEqual(existing.read_bytes(), b'old')
        self.assertEqual(alias.readlink(), existing)
        self.assertCountEqual(self.directory.iterdir(), [existing, alias])

    def test_worker_never_uses_a_non_basename(self):
        for name in ('', '.', '..', '/other.png', '../other.png', 'a\\other.png', 'invalid\x00.png'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.retain(fileName=name)
        self.assertFalse(self.directory.exists())

    def test_verified_download_rejects_bad_bytes_and_retries_same_name(self):
        wanted = hashlib.sha256(b'\x04\x05\x06').hexdigest()
        request = self.packet | dict(action='publish', fileName='retry.png', expectedSha256=wanted)
        failed = self.worker_publish(request)
        self.assertEqual((failed.get('ok'), failed.get('code')), (False, 'checksum-mismatch'))
        self.assertFalse(self.directory.exists())

        accepted = self.worker_publish(request | dict(source='data:image/png,%04%05%06'))
        self.assertTrue(accepted['ok'], accepted)
        leaf = self.directory / 'retry.png'
        self.assertEqual(accepted['originalPath'], str(leaf))
        self.assertEqual(leaf.read_bytes(), b'\x04\x05\x06')
        self.assertEqual(list(self.directory.iterdir()), [leaf])

    def test_invalid_expected_digest_never_publishes(self):
        for value in ('', 'z' * 64, 32, None):
            with self.subTest(value=value):
                reply = self.worker_publish(self.packet | dict(action='publish', fileName='invalid.png', expectedSha256=value))
                self.assertEqual((reply.get('ok'), reply.get('code')), (False, 'invalid-checksum'))
        self.assertFalse(self.directory.exists())

    def worker_publish(self, request):
        reply = subprocess.run([sys.executable, '-B', '-m', 'images.retention', str(self.directory.parent / 'cache')],
                               cwd=PYTHON_SRC, input=json.dumps(request | {'id': 1}) + '\n',
                               text=True, capture_output=True, check=True, timeout=10)
        stage, receipt = map(json.loads, reply.stdout.splitlines())
        self.assertFalse(Path(stage['stage']).exists())
        self.assertEqual(receipt['id'], 1)
        return receipt


if __name__ == '__main__':
    unittest.main()
