#!/usr/bin/env python3
"""Original wallpaper publication tests. Run inside the project test VM."""
import hashlib
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python/src'))
from images.retention import publish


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


if __name__ == '__main__':
    unittest.main()
