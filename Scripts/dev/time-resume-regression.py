#!/usr/bin/env python3
"""Exercise the real Time singleton against an isolated system bus."""
import contextlib
import os
from pathlib import Path
import selectors
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import call, patch

import dbus

from fixture_profile import without_shell_overrides


ROOT = Path(__file__).resolve().parents[2]
LOGIND = 'org.freedesktop.login1'
MANAGER = LOGIND + '.Manager'
MANAGER_PATH = '/org/freedesktop/login1'
SHELL = '''import QtQuick
import DBus 1.0
import qs.Commons

Item {
  id: root
  property bool sawPrepare: false
  property bool reportedPrepare: false
  property int ticks: 0
  property int resumes: 0

  DBusSignalWatcher {
    connection: SystemBus
    service: "org.freedesktop.login1"
    path: "/org/freedesktop/login1"
    iface: "org.freedesktop.login1.Manager"
    member: "PrepareForSleep"
    onReceived: function(member, args) {
      if (args[0] === true)
        root.sawPrepare = true;
    }
  }

  Connections {
    target: Time
    function onNowChanged() {
      root.ticks++;
      if (root.resumes === 1) {
        console.log("TIME_PROBE post-resume tick");
        Qt.quit();
      } else if (root.ticks === 1)
        console.log("TIME_PROBE clock");
      else if (root.sawPrepare && !root.reportedPrepare) {
        root.reportedPrepare = true;
        console.log("TIME_PROBE prepared");
      }
    }
    function onResumed() {
      root.resumes++;
      if (!root.reportedPrepare || root.resumes !== 1) {
        Qt.exit(3);
        return;
      }
      console.log("TIME_PROBE resumed");
    }
  }
}
'''


class TimeResumeTest(unittest.TestCase):
    def test_continuous_output_does_not_extend_marker_deadline(self):
        with patch('time.monotonic', side_effect=[0, 1, 8]), \
                patch('selectors.DefaultSelector') as factory, patch('os.read', return_value=b'other output'):
            selector = factory.return_value.__enter__.return_value
            # Give the old implementation a way to finish too, so the red
            # test fails at the timeout arguments rather than hanging.
            selector.select.side_effect = [[object()], []]
            with self.assertRaisesRegex(AssertionError, 'missing .*marker'):
                self.wait_for(factory, b'marker')
            self.assertEqual(selector.select.call_args_list, [call(timeout=7)])

    def write(self, work, relative, text):
        path = work / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def signal(self, bus, path, interface, sleeping):
        message = dbus.lowlevel.SignalMessage(path, interface, 'PrepareForSleep')
        message.append(dbus.Boolean(sleeping), signature='b')
        bus.send_message(message)
        bus.flush()

    def wait_for(self, output, marker):
        with selectors.DefaultSelector() as ready:
            ready.register(output, selectors.EVENT_READ)
            observed = bytearray()
            deadline = time.monotonic() + 8
            while (remaining := deadline - time.monotonic()) > 0 and ready.select(timeout=remaining):
                chunk = os.read(output.fileno(), 65536)
                if not chunk:
                    break
                observed.extend(chunk)
                if marker in observed:
                    return
        self.fail(f'missing {marker!r}: {observed.decode(errors="replace")}')

    @contextlib.contextmanager
    def owned_child(self, argv, **options):
        with subprocess.Popen(argv, **options) as child:
            try:
                yield child
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=5)

    def test_resume_follows_logind_signal_and_clock_keeps_ticking(self):
        with tempfile.TemporaryDirectory(prefix='time-') as directory:
            work = Path(directory)
            self.write(work, 'shell.qml', SHELL)
            self.write(work, 'Commons/I18n.qml', 'pragma Singleton\nimport QtQuick\nQtObject {}')
            self.write(work, 'Services/System/SoundService.qml', 'pragma Singleton\nimport QtQuick\nQtObject {}')
            shutil.copyfile(ROOT / 'Commons/Time.qml', work / 'Commons/Time.qml')
            runtime = work / 'run'
            runtime.mkdir(mode=0o700)
            address = f'unix:path={runtime}/bus'
            with self.owned_child(['dbus-daemon', '--session', '--nofork', f'--address={address}', '--print-address=1'],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as daemon:
                self.wait_for(daemon.stdout, b'guid=')
                bus = dbus.bus.BusConnection(address)
                # The first clock tick happens before logind appears.
                env = dict(without_shell_overrides(), DBUS_SYSTEM_BUS_ADDRESS=address, DBUS_SESSION_BUS_ADDRESS=address,
                           XDG_RUNTIME_DIR=str(runtime), QT_QPA_PLATFORM='offscreen')
                with self.owned_child(['qs', '-p', str(work / 'shell.qml')], env=env,
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as shell:
                    self.wait_for(shell.stdout, b'TIME_PROBE clock')
                    self.assertEqual(bus.request_name(LOGIND), dbus.bus.REQUEST_NAME_REPLY_PRIMARY_OWNER)
                    self.signal(bus, MANAGER_PATH + '/other', MANAGER, False)
                    self.signal(bus, MANAGER_PATH, LOGIND + '.Other', False)
                    self.signal(bus, MANAGER_PATH, MANAGER, True)
                    self.wait_for(shell.stdout, b'TIME_PROBE prepared')
                    self.signal(bus, MANAGER_PATH, MANAGER, False)
                    self.wait_for(shell.stdout, b'TIME_PROBE post-resume tick')
                    self.assertEqual(shell.wait(timeout=5), 0)
                bus.close()


if __name__ == '__main__':
    unittest.main()
