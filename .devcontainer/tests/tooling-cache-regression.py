#!/usr/bin/env python3
"""CI's cached image layers fit the builds that use them. Run in a test guest.

Compares the options of the cached build with those the jobs really pass; no
image is built.
"""
from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
ACTION = ROOT / '.github/actions/tooling-image/identity.sh'
IMAGES = ('dev', 'image-tools', 'settings-check')
WEEK = '2026-W53'
ENGINE = '''#!/bin/bash
case "$1" in
  --version) echo 'Docker version 29.0.0' ;;
  image) exit 1 ;;
  build) printf '%s\\n' "$@" > "$ENGINE_LOG" ;;
esac
'''


def identity(function, *arguments):
    return subprocess.run(['bash', '-ec', 'source "$0"; "$@"', str(ACTION), function, *map(str, arguments)],
                          capture_output=True, text=True, timeout=60)


def layer_options(words):
    """The build options that decide which cached layers match."""
    return {(name, value) for name, value in zip(words, words[1:]) if name in ('--build-arg', '--target')}


class ToolingCacheTest(unittest.TestCase):
    def options(self, image):
        result = identity('tooling_options', image)
        self.assertEqual(result.returncode, 0, result.stderr)
        return layer_options(result.stdout.split())

    def entry(self, context, image, week=WEEK):
        result = identity('tooling_entry', context, image, week)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith(f'tooling-{week}-{image}-'), result.stdout)
        return result.stdout.strip()

    def test_launcher_builds_with_the_cached_options(self):
        with tempfile.TemporaryDirectory(prefix='tooling-cache-') as directory:
            engine, log = Path(directory) / 'docker', Path(directory) / 'log'
            engine.write_text(ENGINE)
            engine.chmod(0o755)
            subprocess.run([str(ROOT / '.devcontainer/container-run.sh'), '--plain', 'true'], check=True, timeout=60,
                           capture_output=True,
                           env=dict(os.environ, PATH=f'{directory}:{os.environ["PATH"]}',
                                    ATMOSPHERA_CONTAINER_ENGINE='docker', ENGINE_LOG=str(log)))
            self.assertEqual(self.options('dev'), layer_options(log.read_text().splitlines()))

    def test_workflows_build_with_the_cached_options(self):
        for image, workflow in (('image-tools', 'image-decoding'), ('settings-check', 'settings-contracts')):
            with self.subTest(image=image):
                text = (ROOT / f'.github/workflows/{workflow}.yml').read_text().replace('\\\n', ' ')
                self.assertIn(f'image: {image}\n', text)
                build = re.search(r'docker build .*\.devcontainer$', text, re.M)
                self.assertEqual(self.options(image), layer_options(build[0].split()))

    def test_week_image_and_inputs_name_the_entry(self):
        with tempfile.TemporaryDirectory(prefix='tooling-cache-') as directory:
            context = Path(directory) / 'context'
            shutil.copytree(ROOT / '.devcontainer', context, ignore=shutil.ignore_patterns('__pycache__'))
            entries = [self.entry(context, image) for image in IMAGES]
            self.assertEqual(entries, [self.entry(context, image) for image in IMAGES])
            entries.append(self.entry(context, 'dev', '2027-W01'))
            with (context / 'arch-install.sh').open('a') as script:
                script.write('\n')
            entries.append(self.entry(context, 'dev'))
            self.assertEqual(len(set(entries)), len(entries), entries)

    def test_an_unknown_image_or_context_names_nothing(self):
        for arguments in ((ROOT / '.devcontainer', 'other', WEEK), (ROOT / 'missing', 'dev', WEEK)):
            result = identity('tooling_entry', *arguments)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, '')


if __name__ == '__main__':
    unittest.main()
