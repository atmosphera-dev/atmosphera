#!/usr/bin/env python3
"""Check that read-only locker observations do not replace the descriptor."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[2] / 'Scripts/python/locker-unit.py'
SPEC = importlib.util.spec_from_file_location('locker_adapter', SOURCE)
ADAPTER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ADAPTER)


class InspectorTest(unittest.TestCase):
    def setUp(self):
        runtime = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(ADAPTER, 'runtime_root', return_value=runtime))
        self.session = ADAPTER.Session('test-locker-inspect')
        self.job = {'operation': 'inspect', 'session': self.session.session}
        self.data = {'session': self.session.session, 'uid': os.getuid(),
                     'boot': ADAPTER.boot_id(), 'generation': 'test-generation',
                     'phase': 'starting', 'units': {}}

    def test_unchanged_descriptor_keeps_same_file(self):
        self.session.write(self.data)
        with self.session.path.open('rb') as original:
            self.assertEqual(ADAPTER.manage(self.job)['descriptor'], self.data)
            self.assertTrue(os.path.samestat(os.fstat(original.fileno()), self.session.path.stat()))

    def test_changed_unit_members_are_persisted_once(self):
        unit = {'InvocationID': 'test-invocation', 'ControlGroup': '/test-group', 'ActiveState': 'active'}
        member = ADAPTER.proc_identity(os.getpid())
        self.assertIsNotNone(member)
        self.data['units']['real'] = {'name': 'test.service', 'identity': unit, 'members': []}
        self.session.write(self.data)

        with (patch.object(ADAPTER, 'unit_status', return_value=unit),
              patch.object(ADAPTER, 'cgroup_members', return_value=[member])):
            result = ADAPTER.manage(self.job)
            self.assertEqual(result['units']['real']['members'], [member])
            with self.session.locked() as written:
                self.assertEqual(written['units']['real']['members'], [member])
            with self.session.path.open('rb') as changed:
                ADAPTER.manage(self.job)
                self.assertTrue(os.path.samestat(os.fstat(changed.fileno()), self.session.path.stat()))


class WatchUpdateTest(unittest.TestCase):
    def test_initial_changed_and_clock_only_snapshots(self):
        descriptor = {'generation': 'test', 'phase': 'starting'}
        view = {'descriptor': descriptor, 'units': {}, 'now': 1.0}
        facts, changed = ADAPTER.watch_update(None, view)
        self.assertTrue(changed)
        same, changed = ADAPTER.watch_update(facts, dict(view, now=100.0))
        self.assertFalse(changed)
        self.assertEqual(same, facts)
        _, changed = ADAPTER.watch_update(facts, dict(view, descriptor=dict(descriptor, phase='settled')))
        self.assertTrue(changed)
        _, changed = ADAPTER.watch_update(facts, dict(view, units={'real': {'gone': True}}))
        self.assertTrue(changed)


if __name__ == '__main__':
    unittest.main()
