#!/usr/bin/env python3
"""Grouped windows of a real compositor: focusing and closing them.

Guest only. Runs the real compositor service in a private headless sway session
with its own bus and profile, so it never touches the guest's desktop:

TMPDIR=<disk workspace>/tmp python3 -B Scripts/dev/compositor-windows-regression.py

Needs qs, sway, swaymsg, wtype and dbus-run-session. COMPOSITOR_SOURCE selects another
source tree, for running these cases against a parent commit, and
COMPOSITOR_EVIDENCE an existing folder to keep each case's logs in. Every result
is read back from sway, not from the shell that asked for it.
"""
from contextlib import suppress
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
from tempfile import TemporaryDirectory
import time
import unittest

from fixture_profile import isolated_profile
from workspace_guard import require_disk_backed_paths

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(os.environ.get('COMPOSITOR_SOURCE', ROOT)).resolve()
DEADLINE = 20
CLIENT = '''import QtQuick
import Quickshell
ShellRoot {
  FloatingWindow {
    title: Quickshell.env("FIXTURE_TITLE")
    implicitWidth: 200
    implicitHeight: 120
  }
}
'''


def eventually(read, accepts, describe):
    end = time.monotonic() + DEADLINE
    while True:
        value = read()
        if accepts(value):
            return value
        if time.monotonic() > end:
            raise AssertionError(f'{describe}: last seen {value!r}')
        time.sleep(0.05)


def windows_by_workspace(node, workspace=None):
    """Every window sway has, as (workspace name, title, focused)."""
    if node['type'] == 'workspace':
        workspace = node['name']
    found = []
    if node['type'] in ('con', 'floating_con') and node.get('app_id'):
        found.append((workspace, node['name'], node['focused']))
    for child in node['nodes'] + node['floating_nodes']:
        found += windows_by_workspace(child, workspace)
    return found


class SwaySession(unittest.TestCase):
    # Whether the shell sees sway's own IPC, or only the generic protocols.
    sway_backend = True

    def setUp(self):
        require_disk_backed_paths(os.environ.get('TMPDIR', ''))
        directory = TemporaryDirectory(prefix='cw-', dir=os.environ['TMPDIR'])
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.processes = []
        self.addCleanup(self.stop)
        self.addCleanup(self.keep_logs)
        for name in ('client', 'home', 'r'):
            (self.base / name).mkdir(mode=0o700)
        (self.base / 'client/shell.qml').write_text(CLIENT)
        self.tree = self.base / 'shell'
        shutil.copytree(SOURCE, self.tree, symlinks=True, ignore=shutil.ignore_patterns('.git', 'node_modules'))
        self.entry = self.tree / 'compositor-windows.qml'
        self.entry.write_text((ROOT / 'Scripts/dev/fixtures/compositor-windows.qml').read_text())
        self.env = isolated_profile(self.base / 'profile')
        for name in ('WAYLAND_DISPLAY', 'DISPLAY', 'NIRI_SOCKET', 'SWAYSOCK', 'HYPRLAND_INSTANCE_SIGNATURE',
                     'LABWC_PID', 'XDG_CURRENT_DESKTOP', 'DBUS_SESSION_BUS_ADDRESS', 'QT_IM_MODULE'):
            self.env.pop(name, None)
        self.env.update(HOME=str(self.base / 'home'), XDG_RUNTIME_DIR=str(self.base / 'r'), WLR_BACKENDS='headless',
                        WLR_RENDERER='pixman', WLR_LIBINPUT_NO_DEVICES='1', QT_QPA_PLATFORM='wayland',
                        QT_QUICK_BACKEND='software')
        self.start_sway()

    def keep_logs(self):
        if os.environ.get('COMPOSITOR_EVIDENCE'):
            for log in self.base.glob('*.log'):
                shutil.copy2(log, Path(os.environ['COMPOSITOR_EVIDENCE']) / f'{self.id()}-{log.name}')

    def stop(self):
        for process in reversed(self.processes):
            if process.poll() is None:
                process.terminate()
                with suppress(subprocess.TimeoutExpired):
                    process.wait(timeout=10)
            # dbus-run-session leaves sway behind when it is told to end.
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=10)

    def launch(self, command, log, env=None):
        with (self.base / log).open('a') as output:
            process = subprocess.Popen(command, cwd=self.base, env=env or self.env, stdout=output,
                                       stderr=subprocess.STDOUT, start_new_session=True)
        self.processes.append(process)
        return process

    def start_sway(self):
        environment = self.base / 'session.env'
        (self.base / 'sway.conf').write_text(
            f'exec env -0 > {environment}.new && mv {environment}.new {environment}\n')
        self.launch(['dbus-run-session', '--', 'sway', '-c', str(self.base / 'sway.conf')], 'sway.log')
        eventually(environment.exists, bool, 'sway session')
        for line in environment.read_bytes().decode().split('\0'):
            name, _, value = line.partition('=')
            if name in ('WAYLAND_DISPLAY', 'SWAYSOCK', 'DBUS_SESSION_BUS_ADDRESS'):
                self.env[name] = value

    def sway(self, *command):
        run = subprocess.run(['swaymsg', '-r', *command], env=self.env, check=True, capture_output=True, text=True,
                             timeout=DEADLINE)
        return json.loads(run.stdout)

    def native(self):
        return windows_by_workspace(self.sway('-t', 'get_tree'))

    def focused(self):
        return [title for _, title, focused in self.native() if focused]

    def open_window(self, workspace, title):
        before = len(self.native())
        self.sway('workspace', workspace)
        self.launch(['qs', '-p', str(self.base / 'client/shell.qml'), '--no-color'], 'client.log',
                    dict(self.env, FIXTURE_TITLE=title))
        eventually(self.native, lambda rows: len(rows) == before + 1 and (workspace, title, True) in rows,
                   f'{title} on workspace {workspace}')

    def start_shell(self):
        env = dict(self.env)
        if not self.sway_backend:
            del env['SWAYSOCK']
        self.launch(['qs', '-p', str(self.entry), '--no-color'], 'shell.log', env)
        eventually(lambda: self.ipc('gotKey'), lambda answer: answer in ('true', 'false'), 'the shell answers')
        eventually(self.press_key, lambda answer: answer == 'true', 'the shell gets a key press')

    def press_key(self):
        # The first key of a new virtual keyboard can get lost, so callers repeat this.
        subprocess.run(['wtype', '-s', '200', 'a'], env=self.env, check=True, timeout=DEADLINE)
        return self.ipc('gotKey')

    def ipc(self, *arguments):
        run = subprocess.run(['qs', '-p', str(self.entry), 'ipc', 'call', 'windows', *arguments], env=self.env,
                             capture_output=True, text=True, timeout=DEADLINE)
        return run.stdout.strip()

    def groups(self):
        """Titles the shell shows on each workspace, or None until it answers."""
        try:
            rows = json.loads(self.ipc('state'))
        except ValueError:
            return None
        return {row['workspace']: row['titles'] for row in rows}

    def act(self, kind, title):
        self.assertEqual(self.ipc('act', kind, title), 'sent')


class Generic(SwaySession):
    sway_backend = False

    def test_grouped_windows_are_focused_and_closed(self):
        self.open_window('1', 'first')
        self.open_window('1', 'second')
        self.start_shell()
        eventually(self.groups, lambda groups: groups and sorted(sum(groups.values(), [])) == ['first', 'second'],
                   'both windows listed')
        self.act('focus', 'first')
        eventually(self.focused, lambda titles: titles == ['first'], 'sway focuses the first window')
        self.act('close', 'second')
        eventually(self.native, lambda rows: [row[1] for row in rows] == ['first'], 'sway closes the second window')


class Sway(SwaySession):
    def test_windows_stay_with_their_workspace(self):
        # The two unnumbered workspaces hold windows with the same app and title.
        for workspace, title in (('web', 'page'), ('mail', 'page'), ('mail', 'letter'), ('3', 'numbered')):
            self.open_window(workspace, title)
        self.sway('[title="^letter$"]', 'floating', 'enable')
        self.start_shell()
        eventually(self.groups, lambda groups: groups == {'web': ['page'], 'mail': ['letter', 'page'], '3': ['numbered']},
                   'every window on its own workspace')
        self.sway('[title="^letter$"]', 'focus')
        self.sway('move', 'container', 'to', 'workspace', 'web')
        self.sway('workspace', 'web')
        eventually(self.groups, lambda groups: groups == {'web': ['letter', 'page'], 'mail': ['page'], '3': ['numbered']},
                   'a moved window follows')
        self.act('focus', 'letter')
        eventually(self.focused, lambda titles: titles == ['letter'], 'sway focuses the grouped window')
        self.act('close', 'letter')
        eventually(self.native, lambda rows: all(title != 'letter' for _, title, _ in rows), 'sway closes it')
        eventually(self.groups, lambda groups: groups == {'web': ['page'], 'mail': ['page'], '3': ['numbered']},
                   'the closed window leaves its group')


if __name__ == '__main__':
    unittest.main(verbosity=2)
