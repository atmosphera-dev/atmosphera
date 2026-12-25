"""Run real service singletons in a disposable shell with controlled programs.

Services and Helpers are copied unchanged. Only their imports (settings, logging,
notices) and the programs on PATH are stand-ins. Needs TMPDIR inside the assigned VM.
"""
import contextlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from fixture_profile import without_shell_overrides


ROOT = Path(__file__).resolve().parents[2]
COMMONS = {
    'Logger': '''function d(...args) { console.info("LOG", ...args); }
                 function i(...args) { console.info("LOG", ...args); }
                 function w(...args) { console.info("LOG", ...args); }
                 function e(...args) { console.info("LOG", ...args); }''',
    'I18n': 'function tr(key, args) { return key; }',
}

# A `sh` for the front of PATH: scripts about backlights see $WORK instead of /sys/class.
# They wait while $WORK/hold-scan exists.
BACKLIGHT_SH = r'''#!/bin/bash
case "$*" in
*backlight*)
  while [ -e "$WORK/hold-scan" ]; do sleep 0.02; done
  exec /bin/sh "${@//\/sys\/class/$WORK}" ;;
esac
exec /bin/sh "$@"
'''


def add_backlight(work, name, level, connector='', place=''):
    """A backlight under $WORK, hanging off `connector`, off `place`, or off neither."""
    place = place or (f'card1/card1-{connector}' if connector else 'pci')
    device = work / 'devices' / place / name
    device.mkdir(parents=True)
    (device / 'brightness').write_text(f'{level}\n')
    (device / 'max_brightness').write_text('100\n')
    link = work / 'backlight' / name
    link.parent.mkdir(exist_ok=True)
    link.unlink(missing_ok=True)
    link.symlink_to(device)


def singleton(body, imports='import QtQuick'):
    return f'pragma Singleton\n{imports}\nQtObject {{\n{body}\n}}\n'


def argument(value):
    """One value as `qs ipc call` reads it from its command line."""
    if isinstance(value, bool):
        return 'true' if value else 'false'
    text = str(value)
    # Text in brackets would be split into several arguments. JSON allows the space.
    return f' {text}' if text.startswith('[') and text.endswith(']') else text


class ServiceFixture:
    def __init__(self, work):
        self.work = work
        self.shell = work / 'shell'
        self.bin = work / 'bin'
        self.runtime = work / 'run'
        for path in (self.shell, self.bin):
            path.mkdir()
        self.runtime.mkdir(mode=0o700)
        shutil.copytree(ROOT / 'Helpers', self.shell / 'Helpers')
        for name, body in COMMONS.items():
            self.write(f'Commons/{name}.qml', singleton(body))
        self.log = work / 'shell.log'
        self.screens = work / 'screens.json'
        self.screens.write_text(json.dumps({'synchronousWindowSystemEvents': False, 'windowFrameMargins': True, 'screens': [
            {'name': 'TEST-1', 'x': 0, 'y': 0, 'width': 800, 'height': 600,
             'logicalDpi': 96, 'logicalBaseDpi': 96, 'dpr': 1}]}))
        self.child = None

    def write(self, name, text):
        path = self.shell / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def copy(self, *names):
        for name in names:
            path = self.shell / name
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, path)

    def real_settings(self):
        """The real settings owner, on files below HOME. The logger stays a stand-in."""
        for path in sorted((ROOT / 'Commons').rglob('*')):
            # qs loads every type of a module, and these need services.
            if path.is_file() and path.stem not in COMMONS and b'import qs.Services' not in path.read_bytes():
                self.copy(str(path.relative_to(ROOT)))

    def program(self, name, script):
        """Replace the file in one step, so a starting child never sees half of it."""
        staged = self.bin / f'.{name}'
        staged.write_text(script)
        staged.chmod(0o755)
        staged.replace(self.bin / name)

    def environment(self):
        env = dict(without_shell_overrides(), HOME=str(self.work), XDG_RUNTIME_DIR=str(self.runtime), WORK=str(self.work),
                   XDG_CACHE_HOME=str(self.work / 'cache'),
                   QML_IMPORT_PATH=str(self.work / 'modules'), PATH=f'{self.bin}:{os.environ["PATH"]}',
                   QT_QPA_PLATFORM=f'offscreen:configfile={self.screens}')
        for name in ('WAYLAND_DISPLAY', 'DISPLAY', 'NIRI_SOCKET'):
            env.pop(name, None)
        return env

    def start(self, probe):
        """`probe` is the body of an IpcHandler; its functions answer call()."""
        self.write('shell.qml', probe)
        with self.log.open('wb') as log:
            self.child = subprocess.Popen(['qs', '--no-color', '-p', str(self.shell)], env=self.environment(),
                                          stdout=log, stderr=subprocess.STDOUT)
        self.wait(lambda: self.request('ping').returncode == 0, 'fixture shell answers')

    def request(self, member, *arguments):
        return subprocess.run(['qs', '-p', str(self.shell), 'ipc', 'call', 'fixture', member, *map(argument, arguments)],
                              env=self.environment(), text=True, capture_output=True, timeout=20)

    def call(self, member, *arguments):
        result = self.request(member, *arguments)
        if result.returncode:
            raise AssertionError(f'{member}: {result.stderr or result.stdout}\n{self.output()}')
        return result.stdout.strip()

    def state(self):
        return json.loads(self.call('state'))

    def wait(self, observe, what):
        """Wait for an outcome. The limit only ends a run that will never get there."""
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            value = observe()
            if value:
                return value
            if self.child and self.child.poll() is not None:
                raise AssertionError(f'fixture shell exited while waiting for: {what}\n{self.output()}')
            time.sleep(0.05)
        raise AssertionError(f'never observed: {what}\n{self.output()}')

    def output(self):
        return self.log.read_text(errors='replace')[-6000:] if self.log.exists() else ''

    def lines(self, name):
        path = self.work / name
        return path.read_text().splitlines() if path.exists() else []

    def stop(self):
        if self.child and self.child.poll() is None:
            self.child.terminate()
            try:
                self.child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.child.kill()
                self.child.wait(timeout=10)


@contextlib.contextmanager
def service_fixture(name):
    with tempfile.TemporaryDirectory(prefix=f'{name}-', dir=os.environ['TMPDIR']) as scratch:
        fixture = ServiceFixture(Path(scratch))
        try:
            yield fixture
        finally:
            fixture.stop()


def probe(functions, imports='', objects=''):
    return f'''import QtQuick
import Quickshell
import Quickshell.Io
{imports}
ShellRoot {{
  id: probe
{objects}
  IpcHandler {{
    target: "fixture"
    function ping(): string {{ return "pong"; }}
{functions}
  }}
}}
'''
