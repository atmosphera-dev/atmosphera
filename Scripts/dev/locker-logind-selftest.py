#!/usr/bin/env python3
"""Exercise LockerEvents at its authenticated logind event/lookup boundary."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

SPEC = importlib.util.spec_from_file_location('locker_unit', Path(__file__).resolve().parents[1] / 'python/locker-unit.py')
ADAPTER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ADAPTER)


class DBusError(Exception):
    pass


class LogindObservationTest(unittest.TestCase):
    def setUp(self):
        self.events = ADAPTER.LockerEvents.__new__(ADAPTER.LockerEvents)
        self.events.dbus = SimpleNamespace(DBusException=DBusError)
        self.events.session = SimpleNamespace(session='c8')
        self.events.system = object()
        self.events.logind_path = None
        self.events.session_removed = False
        self.events.logind_retry_source = None
        self.events.logind_retry_ms = 250
        self.events.glib = Mock()
        self.events.glib.timeout_add.return_value = 17
        self.events.queue = Mock()

    def test_confirmed_removal_can_arrive_before_resolution(self):
        self.events.call = Mock(side_effect=DBusError('GetSession timed out'))
        self.assertIsNone(self.events.session_state())
        self.events.session_end('c9', '/org/freedesktop/login1/session/c9')
        self.assertFalse(self.events.session_removed)
        self.events.session_end('c8', '/org/freedesktop/login1/session/c8')
        self.events.queue.assert_called_once()
        self.assertEqual(self.events.session_state(), 'closing')
        self.events.call.assert_called_once()

    def test_failed_resolution_retries_until_state_is_known(self):
        self.events.call = Mock(side_effect=[DBusError('GetSession timed out'),
            '/org/freedesktop/login1/session/c8', 'closing'])
        self.assertIsNone(self.events.session_state())
        self.events.queue.assert_not_called()
        self.events.glib.timeout_add.assert_called_once()
        callback = self.events.glib.timeout_add.call_args.args[1]
        self.assertFalse(callback())
        self.events.queue.assert_called_once()
        self.assertEqual(self.events.session_state(), 'closing')


if __name__ == '__main__':
    unittest.main()
