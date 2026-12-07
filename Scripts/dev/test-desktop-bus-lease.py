"""Unit tests for the private sender's acquire, release and close ordering."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock

import dbus


SOURCE = Path(__file__).resolve().parents[1] / 'python' / 'desktop-bus-lease.py'
SPEC = importlib.util.spec_from_file_location('desktop_bus_lease', SOURCE)
worker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(worker)


class LeaseTests(unittest.TestCase):
    def setUp(self):
        self.timeline = Mock()
        self.session = self.timeline.session
        self.system = self.timeline.system
        self.wait = self.timeline.wait
        self.emit = self.timeline.emit

    def test_zero_cookie_releases_on_same_private_sender_and_peer(self):
        self.session.call_blocking.side_effect = [dbus.UInt32(0), None]
        lease = worker.ScreenSaver(self.session, ':1.42', '/org/freedesktop/ScreenSaver', 'Playing audio')
        self.assertEqual(worker.run_lease(lease, lambda: False, self.wait, self.emit), 0)
        iface = 'org.freedesktop.ScreenSaver'
        endpoint = (':1.42', '/org/freedesktop/ScreenSaver', iface)
        from unittest.mock import call
        self.assertEqual(self.timeline.mock_calls, [
            call.session.call_blocking(*endpoint, 'Inhibit', 'ss', ('Atmosphera', 'Playing audio')),
            call.emit('held'),
            call.wait(),
            call.session.call_blocking(*endpoint, 'UnInhibit', 'u', (dbus.UInt32(0),)),
            call.emit('released'),
            call.session.close(),
        ])

    def test_discovery_keeps_original_adapter(self):
        self.system.call_blocking.return_value = None
        lease = worker.Discovery(self.system, ':1.21', '/org/bluez/hci2')
        self.assertEqual(worker.run_lease(lease, lambda: False, self.wait, self.emit), 0)
        from unittest.mock import call
        endpoint = (':1.21', '/org/bluez/hci2', 'org.bluez.Adapter1')
        self.assertEqual(self.system.call_blocking.call_args_list, [
            call(*endpoint, 'StartDiscovery', '', ()),
            call(*endpoint, 'StopDiscovery', '', ()),
        ])
        self.system.close.assert_called_once()

    def test_eof_before_dispatch_does_not_acquire(self):
        lease = worker.Discovery(self.system, ':1.21', '/org/bluez/hci2')
        self.assertEqual(worker.run_lease(lease, lambda: True, self.wait, self.emit), 0)
        self.system.call_blocking.assert_not_called()
        self.wait.assert_not_called()
        self.emit.assert_not_called()
        self.system.close.assert_called_once()

    def test_failed_release_is_observable_and_sender_still_closes(self):
        error = dbus.DBusException('fixture', name='org.freedesktop.DBus.Error.Failed')
        self.system.call_blocking.side_effect = [None, error]
        lease = worker.Discovery(self.system, ':1.21', '/org/bluez/hci2')
        self.assertEqual(worker.run_lease(lease, lambda: False, self.wait, self.emit), 1)
        self.assertEqual(self.emit.call_args.args, ('error', f'release: {error}'))
        self.system.close.assert_called_once()

    def test_no_reply_is_not_success_and_sender_still_closes(self):
        error = dbus.DBusException('fixture', name='org.freedesktop.DBus.Error.NoReply')
        self.session.call_blocking.side_effect = error
        lease = worker.ScreenSaver(self.session, ':1.42', '/org/freedesktop/ScreenSaver', 'test')
        self.assertEqual(worker.run_lease(lease, lambda: False, self.wait, self.emit), 1)
        self.wait.assert_not_called()
        self.emit.assert_called_once_with('error', f'acquire: {error}')
        self.session.close.assert_called_once()

    def test_closed_stdout_does_not_skip_explicit_release(self):
        self.session.call_blocking.side_effect = [dbus.UInt32(1), None]
        self.emit.side_effect = BrokenPipeError
        lease = worker.ScreenSaver(self.session, ':1.42', '/org/freedesktop/ScreenSaver', 'test')
        self.assertEqual(worker.run_lease(lease, lambda: False, self.wait, self.emit), 0)
        self.assertEqual(self.session.call_blocking.call_args.args[-3:], ('UnInhibit', 'u', (dbus.UInt32(1),)))
        self.session.close.assert_called_once()


if __name__ == '__main__':
    unittest.main()
