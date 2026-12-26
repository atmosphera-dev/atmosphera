#!/usr/bin/env python3
"""The reference Locker1 service: what outlives its native child, and what doesn't.

Runs the real fixtures/locker-contract-service.py on a private session bus. A
stand-in for the native lock client reports the events it is told to, so no
screen is locked and no password is involved. Then checks the transitions alone.

    python3 -B Scripts/dev/locker-contract-state-regression.py --work DIR
"""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import unittest

HERE = Path(__file__).resolve().parent
IFACE = 'app.atmosphera.Locker1'
CLIENT = '''#!/usr/bin/env python3
"""Stand-in native lock client: does what the orders file tells it."""
import sys
from pathlib import Path
while True:
    with (Path(sys.argv[1]) / 'orders').open() as orders:
        for order in orders:
            kind, _, value = order.strip().partition(' ')
            if kind == 'exit':
                sys.exit(int(value))
            print(value, end='\\n' if kind == 'line' else '', flush=True)
'''


class Service(unittest.TestCase):
    work = None
    service = None

    def setUp(self):
        import dbus
        import dbus.mainloop.glib
        from gi.repository import GLib
        dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
        self.dbus = dbus
        self.context = GLib.MainContext.default()
        self.fixture = self.work / self.id().rsplit('.', 1)[1]
        self.fixture.mkdir()
        client = self.fixture / 'native-client'
        client.write_text(CLIENT)
        client.chmod(0o755)
        os.mkfifo(self.fixture / 'orders')
        self.process = subprocess.Popen([sys.executable, '-B', str(self.service), '--variant', 'capable',
            '--work', str(self.fixture), '--native-client', str(client)], start_new_session=True)
        self.addCleanup(self.stop)
        self.wait(lambda: (self.fixture / 'ready.json').exists(), 'service ready')
        self.bus = dbus.SessionBus()
        self.locker = self.bus.get_object('app.atmosphera.Locker', '/app/atmosphera/Locker')
        self.signals = []
        for name in ('Secured', 'Unlocked'):
            match = self.bus.add_signal_receiver(
                lambda request, member: self.signals.append((str(member), str(request))),
                signal_name=name, dbus_interface=IFACE, member_keyword='member')
            self.addCleanup(match.remove)

    def stop(self):
        os.killpg(self.process.pid, signal.SIGKILL)  # with its native client
        self.process.wait()

    def wait(self, condition, what):
        deadline = time.monotonic() + 20
        while not condition():
            self.assertIsNone(self.process.poll(), 'service ended before: ' + what)
            self.assertLess(time.monotonic(), deadline, 'no ' + what)
            self.context.iteration(False)
            time.sleep(.01)

    def request(self, request_id):
        self.locker.LockRequest(request_id, dbus_interface=IFACE)

    def state(self, request_id):
        return str(self.locker.RequestState(request_id, dbus_interface=IFACE))

    def seen(self, *events):
        """The service's own record of these events, in order."""
        path = self.fixture / 'events.jsonl'
        rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
        return [(row['event'], row['value']) for row in rows if row['event'] in events]

    def order(self, *orders):
        # Opening the pipe waits for the client that reads it.
        with (self.fixture / 'orders').open('w') as pipe:
            pipe.write(''.join(order + '\n' for order in orders))

    def exits(self, *orders):
        before = len(self.seen('native-exit'))
        self.order(*orders)
        self.wait(lambda: len(self.seen('native-exit')) > before, 'native exit')

    def starts(self):
        return len(self.seen('native-start'))

    LOCKED = 'line {"event": "locked"}'
    AUTHENTICATED = 'line {"event": "authenticated-unlock"}'

    def lose_first_child(self):
        """A secure child dies in the middle of a line, without an unlock."""
        self.request('first')
        self.assertEqual(self.state('first'), 'pending')
        self.exits(self.LOCKED, 'cut {"event": "lock', 'exit 1')
        self.assertEqual(self.seen('Secured'), [('Secured', 'first')])
        self.assertEqual(self.state('first'), 'failed')

    def test_a_known_id_starts_no_second_lock(self):
        self.lose_first_child()
        self.request('first')
        self.assertEqual((self.starts(), self.state('first')), (1, 'failed'))

    def test_a_lost_child_leaves_nothing_secure_behind(self):
        self.lose_first_child()
        # A new ID gets a new child and waits for that child's own lock.
        self.request('second')
        self.assertEqual((self.starts(), self.state('second')), (2, 'pending'))
        self.exits('exit 1')
        self.assertEqual(self.state('second'), 'failed')
        self.assertEqual(self.seen('Secured'), [('Secured', 'first')])

        self.request('third')
        self.assertEqual(self.state('third'), 'pending')
        self.exits(self.LOCKED, self.AUTHENTICATED, 'exit 0')
        self.wait(lambda: len(self.signals) == 3, 'signals of the third request')
        self.assertEqual(self.signals, [('Secured', 'first'), ('Secured', 'third'), ('Unlocked', 'third')])
        self.assertEqual([self.state(name) for name in ('first', 'second', 'third', 'fourth')],
                         ['failed', 'failed', 'unlocked', 'unknown'])
        self.assertEqual(self.starts(), 3)

    def test_after_an_unlock_no_new_lock_starts(self):
        self.request('only')
        self.exits(self.LOCKED, self.AUTHENTICATED, 'exit 0')
        with self.assertRaises(self.dbus.exceptions.DBusException) as refused:
            self.request('late')
        self.assertEqual(refused.exception.get_dbus_name(), IFACE + '.Error.Ended')
        self.request('only')
        self.assertEqual((self.state('only'), self.state('late'), self.starts()), ('unlocked', 'unknown', 1))

    def test_a_secure_lock_answers_each_request(self):
        self.request('one')
        self.order(self.LOCKED)
        self.wait(lambda: self.signals == [('Secured', 'one')], 'first Secured')
        self.request('two')
        self.wait(lambda: self.signals[1:] == [('Secured', 'two')], 'Secured of a joining request')
        self.request('one')
        self.wait(lambda: self.signals[2:] == [('Secured', 'one')], 'Secured of a repeated request')
        self.assertEqual(self.starts(), 1)


class Transitions(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(HERE / 'fixtures'))
        from locker_contract_state import LockContract, Refused
        self.Refused = Refused
        self.started, self.delayed, self.signals = [], [], []
        self.contract = LockContract(self.started.append, self.delayed.append,
            lambda name: self.signals.append(('Secured', name)), lambda name: self.signals.append(('Unlocked', name)))

    def run_delayed(self):
        while self.delayed:
            self.delayed.pop(0)()

    def test_a_late_report_of_an_old_child_changes_nothing(self):
        self.contract.join('old')
        old = self.started[0]
        self.contract.exited(old, 1)
        self.contract.join('new')
        self.contract.observe(old, 'locked')
        self.contract.observe(old, 'authenticated-unlock')
        self.contract.exited(old, 0)
        self.assertEqual((self.contract.state('old'), self.contract.state('new')), ('failed', 'pending'))
        self.assertEqual((self.signals, self.contract.ending), ([], False))
        self.contract.observe(self.started[1], 'locked')
        self.assertEqual(self.signals, [('Secured', 'new')])

    def test_a_delayed_secured_needs_the_same_live_lock(self):
        self.contract.join('one')
        self.contract.observe(self.started[0], 'locked')
        self.contract.join('two')
        self.contract.exited(self.started[0], 1)
        self.contract.join('three')
        self.contract.observe(self.started[1], 'locked')
        self.run_delayed()
        self.assertEqual(self.signals, [('Secured', 'one'), ('Secured', 'three')])

    def test_a_request_that_just_joined_hears_secured_before_unlocked(self):
        self.contract.join('one')
        self.contract.observe(self.started[0], 'locked')
        self.contract.join('two')
        self.contract.join('two')
        self.contract.observe(self.started[0], 'authenticated-unlock')
        self.contract.exited(self.started[0], 0)
        self.run_delayed()
        self.assertEqual(self.signals, [('Secured', 'one'), ('Unlocked', 'one'), ('Secured', 'two'), ('Unlocked', 'two')])

    def test_a_cut_line_ends_with_its_child(self):
        self.contract.join('one')
        self.assertEqual(self.started[0].events(b'{"event": "ready"}\n{"eve'), ['ready'])
        self.assertEqual(self.started[0].events(b'nt": "locked"}\n'), ['locked'])
        self.assertEqual(self.started[0].events(b'{"event": "lock'), [])
        self.contract.exited(self.started[0], 1)
        self.contract.join('two')
        self.assertEqual(self.started[1].events(b'{"event": "locked"}\n'), ['locked'])

    def test_a_client_that_does_not_start_fails_its_request_for_good(self):
        def broken(occurrence):
            raise OSError('no such client')
        start, self.contract.start = self.contract.start, broken
        with self.assertRaises(OSError):
            self.contract.join('one')
        self.contract.start = start
        self.assertFalse(self.contract.join('one'))
        self.assertEqual((self.contract.state('one'), self.started), ('failed', []))
        self.assertTrue(self.contract.join('two'))
        self.assertEqual((self.contract.state('two'), len(self.started)), ('pending', 1))

    def test_an_unlock_needs_a_password_a_lock_and_a_clean_exit(self):
        for events, status, state in ((('locked',), 0, 'failed'), (('locked', 'authenticated-unlock'), 1, 'failed'),
                                      (('authenticated-unlock',), 0, 'failed'), (('locked', 'authenticated-unlock'), 0, 'unlocked')):
            with self.subTest(events=events, status=status):
                self.setUp()
                self.contract.join('one')
                for event in events:
                    self.contract.observe(self.started[0], event)
                self.contract.exited(self.started[0], status)
                self.assertEqual(self.contract.state('one'), state)

    def test_a_bad_id_starts_nothing(self):
        for name in ('', 'a b', 'x' * 129, 'line\n'):
            with self.assertRaises(self.Refused) as refused:
                self.contract.join(name)
            self.assertEqual(refused.exception.error, 'InvalidRequest')
        self.assertEqual((self.started, self.contract.requests), ([], {}))

    def test_lock_without_an_id_starts_once(self):
        self.contract.join()
        self.contract.join()
        self.contract.join('one')
        self.assertEqual((len(self.started), list(self.contract.requests)), (1, ['one']))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--work', type=Path, required=True, help='new directory in the locker workspace of the guest')
    parser.add_argument('--service', type=Path, default=HERE / 'fixtures/locker-contract-service.py')
    parser.add_argument('--on-private-bus', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not args.on_private_bus:
        os.execvp('dbus-run-session', ['dbus-run-session', '--', sys.executable, '-B', *sys.argv, '--on-private-bus'])
    args.work.mkdir()
    Service.work, Service.service = args.work.resolve(), args.service.resolve()
    unittest.main(argv=sys.argv[:1], verbosity=2, warnings='ignore')
