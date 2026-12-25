#!/usr/bin/env python3
"""Every input of the development image changes its tag. Run in a test guest.

Uses the real launcher with a stand-in engine; no container is started. The
inputs come from the build context itself, not from a list kept here.
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

DEVCONTAINER = Path(__file__).resolve().parents[1]
ENGINE = r'''#!/bin/bash
case "$1" in
  --version) echo "$ENGINE_VERSION" ;;
  info)
    if [ "${2:-}" = --format ]; then
      case "$3" in *Rootless*) echo true ;; *) echo '[name=seccomp]' ;; esac
    fi ;;
  image) [ -e "$ENGINE_STATE/${3##*:}" ] ;;
  build)
    shift
    while [ $# -gt 0 ]; do
      case "$1" in
        --tag) : > "$ENGINE_STATE/${2##*:}"; echo "build ${2##*:}" >> "$ENGINE_LOG"; shift ;;
        --build-arg) echo "argument $2" >> "$ENGINE_LOG"; shift ;;
      esac
      shift
    done ;;
  run)
    for word in "$@"; do
      case "$word" in localhost/atmosphera-dev:*) echo "run ${word##*:}" >> "$ENGINE_LOG" ;; esac
    done ;;
esac
'''


class ImageIdentityTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='image-identity-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.context = self.checkout('checkout')
        self.engines = self.root / 'engines'
        self.engines.mkdir()
        for name in ('podman', 'docker'):
            (self.engines / name).write_text(ENGINE)
            (self.engines / name).chmod(0o755)
        self.log = self.root / 'engine.log'
        (self.root / 'state').mkdir()

    def checkout(self, name):
        context = self.root / name / '.devcontainer'
        shutil.copytree(DEVCONTAINER, context, ignore=shutil.ignore_patterns('__pycache__'))
        return context

    def launch(self, context=None, engine='podman'):
        self.log.write_text('')
        version = 'podman version 6.1.3' if engine == 'podman' else 'Docker version 28.3.3'
        return subprocess.run([str((context or self.context) / 'container-run.sh'), '--plain', 'true'],
                              env=dict(os.environ, PATH=f'{self.engines}:{os.environ["PATH"]}',
                                       ATMOSPHERA_CONTAINER_ENGINE=engine, ENGINE_VERSION=version,
                                       ENGINE_LOG=str(self.log), ENGINE_STATE=str(self.root / 'state')),
                              capture_output=True, text=True, timeout=60)

    def tag(self, context=None, engine='podman'):
        """The image the launcher ran, and whether it built it first."""
        result = self.launch(context, engine)
        self.assertEqual(result.returncode, 0, result.stderr)
        words = [line.split() for line in self.log.read_text().splitlines()]
        ran = [word[1] for word in words if word[0] == 'run']
        self.assertEqual(len(ran), 1, self.log.read_text())
        self.assertRegex(ran[0], re.compile(r'\A[0-9a-f]{16}\Z'))
        return ran[0], ['build', ran[0]] in words

    def test_every_copied_file_changes_the_tag(self):
        copied = {name for line in (self.context / 'Dockerfile').read_text().splitlines()
                  if line.startswith('COPY ') for name in line.split()[1:-1] if not name.startswith('--')}
        self.assertIn('imvqml-arch-runtime.sh', copied)
        files = [path for path in self.context.rglob('*') if path.is_file()]
        self.assertLessEqual(copied, {path.relative_to(self.context).as_posix() for path in files})
        seen = {self.tag()[0]}
        for path in files:
            with self.subTest(path=path.relative_to(self.context).as_posix()):
                path.write_bytes(path.read_bytes() + b'\n')
                tag, built = self.tag()
                self.assertTrue(built)
                self.assertNotIn(tag, seen)
                seen.add(tag)

    def test_names_modes_links_and_new_files_change_the_tag(self):
        def add():
            (self.context / 'new input').write_text('one')

        def hide():
            (self.context / 'new input').rename(self.context / '.new input')

        def execute():
            (self.context / '.new input').chmod(0o755)

        def link():
            (self.context / 'link').symlink_to('Dockerfile')

        def retarget():
            (self.context / 'link').unlink()
            (self.context / 'link').symlink_to('atmo-dev.sh')

        def directory():
            (self.context / 'empty').mkdir()

        seen = {self.tag()[0]}
        for change in (add, hide, execute, link, retarget, directory):
            with self.subTest(change=change.__name__):
                change()
                tag, built = self.tag()
                self.assertTrue(built)
                self.assertNotIn(tag, seen)
                seen.add(tag)

    def test_the_contents_of_a_linked_dockerfile_count(self):
        recipe = self.context.parent / 'Dockerfile.dev'
        (self.context / 'Dockerfile').rename(recipe)
        (self.context / 'Dockerfile').symlink_to('../Dockerfile.dev')
        first, _ = self.tag()
        recipe.write_text(recipe.read_text() + '\n')
        second, built = self.tag()
        self.assertTrue(built)
        self.assertNotEqual(second, first)

    def test_same_content_keeps_the_tag(self):
        tag, built = self.tag()
        self.assertTrue(built)
        os.utime(self.context / 'Dockerfile', (1, 1))
        self.assertEqual(self.tag(), (tag, False))
        self.assertEqual(self.tag(self.checkout('another place')), (tag, False))

    def test_build_arguments_are_part_of_the_tag(self):
        podman, _ = self.tag()
        self.assertIn('argument DEV_UID=1000', self.log.read_text())
        # Docker builds with the caller's IDs, so give it others than 1000:1000.
        fake = self.engines / 'id'
        fake.write_text('#!/bin/sh\necho 1234\n')
        fake.chmod(0o755)
        docker, built = self.tag(engine='docker')
        self.assertTrue(built)
        self.assertIn('argument DEV_GID=1234', self.log.read_text())
        self.assertNotEqual(docker, podman)

    def test_an_input_that_cannot_be_read_stops_the_launcher(self):
        os.mkfifo(self.context / 'pipe')
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('pipe', result.stderr)
        self.assertEqual(self.log.read_text(), '')


if __name__ == '__main__':
    unittest.main()
