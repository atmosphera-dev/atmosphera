#!/usr/bin/env python3
"""A stopped loader shell is gone with everything it started, not only its first process."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('loader', Path(__file__).with_name('plugin-loader-regression.py'))
loader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(loader)

# The first process ends at once; the one it started needs a moment longer, or refuses to end.
SHELL = '''import signal, sys, time
def leave(*_):
    time.sleep(.5)
    sys.exit(0)
signal.signal(signal.SIGTERM, signal.SIG_IGN if sys.argv[2] == 'refuses' else leave)
open(sys.argv[1], 'w').write('ready')
time.sleep(60)
'''
WRAPPER = 'import subprocess, sys, time; subprocess.Popen([sys.executable, "-c", *sys.argv[1:]]); time.sleep(60)'


class StopGroup(unittest.TestCase):
    def stopped(self, manner, seconds):
        with tempfile.TemporaryDirectory() as folder:
            ready = Path(folder) / 'ready'
            proc = subprocess.Popen([sys.executable, '-c', WRAPPER, SHELL, str(ready), manner], start_new_session=True)
            try:
                while not ready.exists() or not ready.read_text():
                    self.assertIsNone(proc.poll())
                loader.stop_group(proc, seconds)
                with self.assertRaises(ProcessLookupError):
                    os.killpg(proc.pid, 0)
            finally:
                try:
                    os.killpg(proc.pid, loader.signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()

    def test_waits_for_the_shell_behind_the_first_process(self):
        self.stopped('leaves', 20)

    def test_ends_a_shell_that_refuses(self):
        self.stopped('refuses', 1)


if __name__ == '__main__':
    unittest.main()
