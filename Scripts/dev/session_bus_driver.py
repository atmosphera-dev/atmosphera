"""Drive a staged service over a private bus with real D-Bus callers (VM only)."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import gi

gi.require_version('Gio', '2.0')
from gi.repository import Gio, GLib

from fixture_profile import without_shell_overrides
from session_ownership_support import environment, report, stage


DBUS = 'org.freedesktop.DBus'
PROPERTIES = DBUS + '.Properties'
FIXTURE = 'app.atmosphera.Fixture'


def check(name, ok, detail=None):
    print('CHECK ' + json.dumps(dict(name=name, ok=bool(ok), detail=None if ok else detail), default=str), flush=True)


def equal(name, actual, expected):
    check(name, actual == expected, dict(actual=actual, expected=expected))


def wait(predicate, timeout=10):
    """Dispatch this process's bus traffic until the predicate holds."""
    context = GLib.MainContext.default()
    end = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > end:
            return False
        if not context.iteration(False):
            time.sleep(.01)
    return True


def connect():
    """A caller of its own: closing it is what a crashed client looks like."""
    flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
    connection = Gio.DBusConnection.new_for_address_sync(os.environ['DBUS_SESSION_BUS_ADDRESS'], flags, None, None)
    connection.set_exit_on_close(False)
    return connection


def call(connection, service, path, interface, method, arguments=None):
    """The unpacked reply, or the D-Bus error name."""
    try:
        reply = connection.call_sync(service, path, interface, method, arguments, None, Gio.DBusCallFlags.NO_AUTO_START, 5000, None)
        return reply.unpack()
    except GLib.Error as error:
        return Gio.DBusError.get_remote_error(error) or str(error)


def own(connection, name):
    return call(connection, DBUS, '/org/freedesktop/DBus', DBUS, 'RequestName', GLib.Variant('(su)', (name, 4)))


class Shell:
    """The staged config, answering control calls at the fixture name."""

    def __init__(self, folder):
        self.work = Path(folder)
        self.control = connect()

    def __enter__(self):
        self.log = (self.work / 'qs.log').open('w+')
        self.child = subprocess.Popen(['qs', '-p', str(self.work / 'shell/shell.qml'), '--no-color'], stdout=self.log,
                                      stderr=subprocess.STDOUT, env=without_shell_overrides())
        started = wait(lambda: call(self.control, DBUS, '/org/freedesktop/DBus', DBUS, 'NameHasOwner',
                                    GLib.Variant('(s)', (FIXTURE,))) == (True,), 30)
        if not started:
            self.__exit__()  # Python calls it only after a successful start.
            raise AssertionError('staged shell did not start')
        return self

    def __exit__(self, *_error):
        self.child.terminate()
        self.child.wait(timeout=15)
        self.log.seek(0)
        print(self.log.read(), flush=True)
        self.log.close()

    def fixture(self, method, argument=''):
        """Run one fixture command; every one takes and returns JSON text."""
        reply = call(self.control, FIXTURE, '/fixture', FIXTURE, 'Run', GLib.Variant('(ss)', (method, json.dumps(argument))))
        return json.loads(reply[0]) if isinstance(reply, tuple) else reply


# Fixture QML adds "property var commands": name -> function(argument).
CONTROL = r'''
import DBus 1.0
import QtQuick

DBusAdaptor {
  id: root
  property var _commands: ({})
  service: "app.atmosphera.Fixture"
  path: "/fixture"
  iface: "app.atmosphera.Fixture"
  connection: SessionBus

  function run(name: string, argument: string): string {
    const result = root._commands[name](JSON.parse(argument));
    return JSON.stringify(result === undefined ? null : result);
  }
}
'''


def run_driver(case, source, files, stubs, entry, script):
    with tempfile.TemporaryDirectory(prefix=case + '-') as folder:
        work = Path(folder)
        stage(source, work / 'shell', files, {'Control.qml': CONTROL, **stubs}, entry)
        result = subprocess.run(['dbus-run-session', '--', sys.executable, '-B', script, '--driver', case, str(work)],
                                text=True, capture_output=True, timeout=180, check=False, env=environment(work))
        return report(case, result.stdout + result.stderr, result.returncode)


def main(drivers):
    """True when this process is the driver half and has finished its case."""
    if sys.argv[1:2] != ['--driver']:
        return False
    # Fixtures may stand in for system services on the same private bus.
    os.environ['DBUS_SYSTEM_BUS_ADDRESS'] = os.environ['DBUS_SESSION_BUS_ADDRESS']
    drivers[sys.argv[2]](Path(sys.argv[3]))
    print('SEQUENCE_DONE', flush=True)
    return True
