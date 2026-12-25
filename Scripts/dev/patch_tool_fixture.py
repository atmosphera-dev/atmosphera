"""Throwaway repositories for the patch tool regressions. Guest only.

Every repository, the bare one that stands in for the remote included, is below one
temporary directory. The caller's Git configuration, keys and hooks aren't read.
"""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

DEV = Path(__file__).resolve().parent


class PatchToolTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='patch-tool-')
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.env = {name: value for name, value in os.environ.items() if not name.startswith('GIT_')}
        self.env.update(HOME=str(self.base), GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1',
                        GIT_TERMINAL_PROMPT='0', GIT_CEILING_DIRECTORIES=str(self.base), LC_ALL='C.UTF-8',
                        GIT_AUTHOR_NAME='Fixture', GIT_AUTHOR_EMAIL='fixture@example.test',
                        GIT_COMMITTER_NAME='Fixture', GIT_COMMITTER_EMAIL='fixture@example.test')
        self.repo = self.base / 'repo'
        self.repo.mkdir()
        self.git('init', '-q', '-b', 'main')

    def git(self, *args, cwd=None, check=True):
        result = subprocess.run(['git', *map(str, args)], cwd=cwd or self.repo, env=self.env, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=60)
        if check:
            self.assertEqual(result.returncode, 0, f'git {args}: {result.stderr}')
        return result.stdout.strip() if check else result

    def commit(self, subject, _cwd=None, _allow_empty=False, **files):
        """Commit files given as name=text; "__" is a slash and "_" a dot."""
        cwd = _cwd or self.repo
        for name, text in files.items():
            path = cwd / name.replace('__', '/').replace('_', '.')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.git('add', '-A', cwd=cwd)
        self.git('commit', '-q', '-m', subject, *(['--allow-empty'] if _allow_empty else []), cwd=cwd)
        return self.head(cwd)

    def head(self, cwd=None):
        return self.git('rev-parse', 'HEAD', cwd=cwd)

    def install(self, script):
        """Put the tool under test outside the repository, so that it isn't a change in it."""
        target = self.base / script
        shutil.copy(DEV / script, target)
        return target

    def run_tool(self, script, *args, answers='', cwd=None, path=None):
        env = dict(self.env, PATH=f'{path}:{self.env["PATH"]}') if path else self.env
        return subprocess.run(['bash', str(self.base / script), *map(str, args)], cwd=cwd or self.repo, env=env,
                              input=answers, capture_output=True, text=True, timeout=120)
