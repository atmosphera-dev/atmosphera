#!/usr/bin/env python3
"""The battery lifecycle proof tells an ended helper from one that ran out; guest only.

    TMPDIR=/guest/disk python3 -B Scripts/dev/plugin-settings-battery-retirement-selftest.py
"""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
spec = importlib.util.spec_from_file_location('battery_lifecycle', HERE / 'plugin-settings-battery-monitor-lifecycle-regression.py')
lifecycle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lifecycle)


def is_held(marker):
    """Whether the helper has written down completely who it is."""
    try:
        return json.loads(marker.read_text()).keys() == {'pid', 'start'}
    except (FileNotFoundError, json.JSONDecodeError):
        return False


class Retirement(unittest.TestCase):
    def setUp(self):
        self.case = Path(self.enterContext(tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])))
        (self.case / 'endpoint').write_text(lifecycle.ENDPOINT)
        (self.case / 'probe').write_text(lifecycle.RETIREMENT_PROBE)
        (self.case / 'hold-base').touch()

    def hold(self, battery, held, seconds):
        helper = subprocess.Popen([sys.executable, '-B', str(self.case / 'endpoint'), battery], stdout=subprocess.PIPE,
                                  env=dict(os.environ, PHA_BATTERY_CASE=str(self.case), PHA_BATTERY_HOLD_SECONDS=str(seconds)))
        self.addCleanup(helper.communicate)
        self.addCleanup(helper.kill)
        deadline = time.monotonic() + 20
        while not is_held(self.case / held):
            self.assertLess(time.monotonic(), deadline, 'helper is not held')
            time.sleep(.01)
        return helper

    def probe(self, *arguments):
        return subprocess.run([sys.executable, '-B', str(self.case / 'probe'), *arguments], text=True, capture_output=True,
                              env=dict(os.environ, PHA_BATTERY_CASE=str(self.case)), timeout=20)

    def test_a_marker_counts_once_it_is_complete(self):
        marker = self.case / 'held'
        self.assertFalse(is_held(marker))
        for text, held in (('', False), ('{"pid": 7, "sta', False), ('{"pid": 7, "start": "9"}', True)):
            marker.write_text(text)
            self.assertEqual(is_held(marker), held, text)

    def test_each_held_helper(self):
        for battery, held, release, receipt, arguments in (('held-battery', 'held', 'release', 'retirement.json', ()),
                                                           ('BAT0', 'base-held', 'base-release', 'last-retirement.json', ('base',))):
            for ending, status in (('ended', 0), ('ran out', 2), ('released', 2)):
                with self.subTest(battery=battery, ending=ending):
                    for name in (held, release, receipt):
                        (self.case / name).unlink(missing_ok=True)
                    helper = self.hold(battery, held, .5 if ending == 'ran out' else 60)
                    if ending != 'ran out':
                        self.assertEqual(self.probe(*arguments).returncode, 1, 'a running helper is not retired')
                    if ending == 'ended':
                        helper.terminate()
                    elif ending == 'released':
                        (self.case / release).touch()
                    helper.wait(timeout=20)
                    result = self.probe(*arguments)
                    self.assertEqual(result.returncode, status, result.stdout + result.stderr)
                    self.assertEqual((self.case / receipt).exists(), status == 0)
                    self.assertEqual(any(self.case.glob(f'expired-{helper.pid}-*')), ending == 'ran out')


if __name__ == '__main__':
    unittest.main(verbosity=2)
