#!/usr/bin/env python3
"""Every request of the niri lifetime endpoint says which run it belongs to; guest only.

    TMPDIR=/guest/disk python3 -B Scripts/dev/plugin-niri-run-identity-selftest.py
"""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
spec = importlib.util.spec_from_file_location('niri_lifetime', HERE / 'plugin-settings-niri-lifetime-regression.py')
lifetime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lifetime)


class RunIdentity(unittest.TestCase):
    def setUp(self):
        self.case = Path(self.enterContext(tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])))
        (self.case / 'requests.jsonl').write_text('')
        self.endpoint = self.case / 'niri'
        self.endpoint.write_text(lifetime.native.ENDPOINT)
        self.endpoint.chmod(0o755)

    def ask(self, environment):
        return subprocess.run([self.endpoint, 'msg', '-j', 'windows'], env=environment, text=True, capture_output=True, timeout=20)

    def test_a_run_owns_its_requests_whatever_the_caller_set(self):
        for inherited in ({}, {'PHA_NIRI_RUN': 'stranger', 'PHA_NIRI_CASE': '/nowhere'}):
            with self.subTest(inherited=inherited), patch.dict(os.environ, inherited):
                (self.case / 'requests.jsonl').write_text('')
                result = self.ask(lifetime.run_environment(os.environ, self.case, 'auto-typed'))
                self.assertEqual(result.returncode, 0, result.stderr)
                rows = lifetime.run_requests(self.case, 'auto-typed')
                self.assertEqual([(row['endpoint'], row['argv']) for row in rows], [('niri', ['msg', '-j', 'windows'])])

    def test_requests_of_another_run_are_refused(self):
        self.ask(lifetime.run_environment(os.environ, self.case, 'auto-hot'))
        with self.assertRaisesRegex(RuntimeError, 'another run than auto-typed'):
            lifetime.run_requests(self.case, 'auto-typed')

    def test_the_endpoint_needs_a_run(self):
        environment = lifetime.run_environment(os.environ, self.case, 'auto-typed')
        del environment['PHA_NIRI_RUN']
        result = self.ask(environment)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('PHA_NIRI_RUN', result.stderr)
        self.assertEqual(lifetime.run_requests(self.case, 'auto-typed'), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
