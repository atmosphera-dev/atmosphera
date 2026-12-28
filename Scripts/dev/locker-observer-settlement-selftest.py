#!/usr/bin/env python3
"""The lock observer's own health decides whether a proof may pass; guest only.

Usage: TMPDIR=/guest/disk python Scripts/dev/locker-observer-settlement-selftest.py
Followers and observers are small real processes. No session is read, locked or unlocked.
"""
import ast
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from fixture_resources import FixtureResources  # noqa: E402
from locker_observer_support import ObserverRecord, settle_follower, settled_events  # noqa: E402


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), HERE / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def follower(script):
    process = subprocess.Popen([sys.executable, '-u', '-c', 'import signal, sys, time\n' + script],
                               stdout=subprocess.PIPE, stdin=subprocess.PIPE)
    assert process.stdout.readline() == b'ready\n'
    return process


# The stop is held back until the follower waits for it: one that comes just before a sleep would be slept through.
UNTIL_STOPPED = 'signal.pthread_sigmask(signal.SIG_BLOCK, [signal.SIGTERM])\nprint("ready", flush=True)\nsignal.sigwait([signal.SIGTERM])\n'
FLUSHES = UNTIL_STOPPED + 'sys.stdout.write("last words\\n" * 20000)'


class SettlementTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])))
        self.path = self.work / 'events.jsonl'

    def events(self):
        return [json.loads(line) for line in self.path.read_text().splitlines()]

    def test_record_of_a_healthy_observer(self):
        with ObserverRecord(self.path) as record:
            record.emit('initial', locked=False)
        self.assertEqual([(event['kind'], event.get('passed')) for event in self.events()], [('initial', None), ('end', True)])

    def test_record_keeps_every_failure(self):
        with self.assertRaises(ExceptionGroup), ObserverRecord(self.path) as record:
            with FixtureResources() as resources:
                for name in ('journal', 'notification'):
                    resources.defer(self.broken, name)
                record.fail('unit sample: gone')
        end = self.events()[-1]
        self.assertEqual((end['kind'], end['passed']), ('end', False))
        for text in ('unit sample: gone', 'journal', 'notification'):
            self.assertIn(text, str(end['errors']))

    def broken(self, name):
        raise OSError(name)

    def test_failure_that_cannot_be_written_still_counts(self):
        with ObserverRecord(self.path) as record:
            with patch.object(record, 'emit', side_effect=OSError('disk full')):
                record.fail('unit sample: gone')
        self.assertFalse(self.events()[-1]['passed'])

    def test_follower_is_drained(self):
        seen = []
        settle_follower('journal', follower(FLUSHES), seen.append)
        self.assertEqual(seen[0].count(b'last words\n'), 20000)

    def test_follower_that_had_ended(self):
        process = follower('print("ready", flush=True)')
        process.wait(timeout=30)
        with self.assertRaisesRegex(RuntimeError, 'journal ended on its own with exit status 0'):
            settle_follower('journal', process, lambda _chunk: None)

    def test_follower_that_fails_while_it_is_stopped(self):
        process = follower(UNTIL_STOPPED + 'sys.exit(1)')
        with self.assertRaisesRegex(RuntimeError, 'journal ended with exit status 1'):
            settle_follower('journal', process, lambda _chunk: None)

    def test_follower_that_does_not_stop(self):
        process = follower('signal.signal(signal.SIGTERM, signal.SIG_IGN)\nprint("ready", flush=True)\ntime.sleep(600)')
        with self.assertRaisesRegex(RuntimeError, 'did not stop'):
            settle_follower('journal', process, lambda _chunk: None, timeout=.5)
        self.assertIsNotNone(process.poll())

    def test_last_output_that_cannot_be_read(self):
        with self.assertRaises(ValueError):
            settle_follower('journal', follower(FLUSHES), json.loads)

    def observer(self, status, *events):
        self.path.write_text(''.join(json.dumps(event) + '\n' for event in events))
        return follower(f'print("ready", flush=True)\nsys.stdin.read()\nsys.exit({status})')

    def test_proof_reads_only_a_healthy_observer(self):
        lock, good = dict(kind='compositor-lock', locked=True), dict(kind='end', passed=True, errors=[])
        observer = self.observer(0, lock, good)
        for _ in range(2):  # a finalizer may settle it again
            self.assertEqual(settled_events(observer, self.path), [lock, good])
        for status, events, text in (
                (23, (lock, good), 'exit status 23'), (0, (lock,), 'end record'), (0, (), 'end record'),
                (0, (lock, dict(kind='end')), 'end record'), (0, (lock, dict(good, passed=False)), 'end record'),
                (0, (dict(kind='observer-error', message='unit sample: gone'), good), 'unit sample: gone')):
            with self.subTest(text=text, events=events), self.assertRaisesRegex(AssertionError, text):
                settled_events(self.observer(status, *events), self.path)

    def test_proof_publishes_after_its_own_clean_up(self):
        proof = load('locker-owner-proof')
        with patch.object(proof, 'prove', return_value=(self.work, 'owner-fast')):
            proof.main()
        self.assertEqual((self.work / 'result.txt').read_text(), 'PASS owner-fast\n')
        (self.work / 'result.txt').unlink()
        with patch.object(proof, 'prove', side_effect=OSError('password not restored')), self.assertRaises(OSError):
            proof.main()
        self.assertFalse((self.work / 'result.txt').exists())

    def test_every_way_to_pass_settles_the_observer_first(self):
        tree = ast.parse((HERE / 'locker-owner-proof.py').read_text())
        prove = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'prove')
        nested = {inner for node in ast.walk(prove) if isinstance(node, ast.FunctionDef) and node is not prove
                  for inner in ast.walk(node)}
        returns = sorted(node.lineno for node in ast.walk(prove) if isinstance(node, ast.Return) and node not in nested)
        settled = sorted(node.lineno for node in ast.walk(prove) if isinstance(node, ast.Call)
                         and ast.unparse(node.func) == 'settled_events')
        self.assertEqual((len(returns), len(settled)), (4, 4))
        for before, call, after in zip([0, *returns], settled, returns):
            self.assertTrue(before < call < after, (before, call, after))


if __name__ == '__main__':
    unittest.main()
