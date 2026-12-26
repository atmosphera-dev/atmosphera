#!/usr/bin/env python3
"""Idle commands saved before the handlers, in the real shell that goes idle. Guest only.

Needs a Sway session nobody touches. Programs that would suspend the machine or
turn its monitors off only leave a note here.
"""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time

from fixture_profile import isolated_profile, without_compositors
from probe_files import ProbeFiles
from workspace_guard import require_disk_backed_paths

ROOT = Path(__file__).resolve().parents[2]
FINAL = '''#!/bin/bash
case "$*" in
*{match}*) echo "built-in {name}" >> "$CASE_WORK/actions" ;;
*) exec /usr/bin/{program} "$@" ;;
esac
'''
QML_ERRORS = ('TypeError:', 'ReferenceError:', 'SyntaxError:', 'Failed to load configuration')


def note(text):
    return f'echo {text} >> "$CASE_WORK/actions"'


def settings(handlers):
    return {
        'settingsVersion': 62,
        'general': {'showChangelogOnStartup': False, 'lockScreenEnabled': False, 'lockOnSuspend': False},
        'hooks': {'enabled': True, 'handlers': handlers},
        'idle': {'enabled': True, 'screenOffTimeout': 3, 'lockTimeout': 0, 'suspendTimeout': 5, 'fadeDuration': 1,
                 'screenOffCommand': note('old screenOff'), 'lockCommand': note('old lock'), 'suspendCommand': note('old suspend')},
    }


def stop(leader):
    """End the shell with its bus and children, which would outlive the leader."""
    for sent in (signal.SIGTERM, signal.SIGKILL):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            leader.poll()
            try:
                os.killpg(leader.pid, sent)
            except ProcessLookupError:
                return
            time.sleep(0.1)
    raise AssertionError('the shell does not end')


def run(case, handlers, expected, lock):
    with tempfile.TemporaryDirectory(prefix=f'idle-{case}-') as folder:
        work = Path(folder)
        env = dict(without_compositors(isolated_profile(work / 'profile', home=True)), CASE_WORK=str(work), QML_DISABLE_DISK_CACHE='1',
                   PATH=f'{work}/bin:{os.environ["PATH"]}', XDG_CURRENT_DESKTOP='sway',
                   SWAYSOCK=os.environ.get('SWAYSOCK') or str(next(Path(os.environ['XDG_RUNTIME_DIR']).glob('sway-ipc.*.sock'))))
        for name in ('config', 'state', 'cache'):
            (work / name).mkdir()
            env[f'ATMOSPHERA_{name.upper()}_DIR'] = str(work / name)
        (work / 'config/settings.json').write_text(json.dumps(settings(handlers)))
        (work / 'bin').mkdir()
        for program, match, name in (('systemctl', 'suspend', 'suspend'), ('loginctl', 'suspend', 'suspend'),
                                     ('swaymsg', 'dpms off', 'screenOff')):
            path = work / 'bin' / program
            path.write_text(FINAL.format(program=program, match=match.replace(' ', '\\ '), name=name))
            path.chmod(0o755)

        probe = ProbeFiles(ROOT, ROOT / 'Scripts/dev/fixtures/idle-commands.qml')
        log = work / 'shell.log'
        with log.open('wb') as output:
            shell = subprocess.Popen(['dbus-run-session', '--', 'qs', '-p', str(probe.probe), '--no-color'], env=env,
                                     stdout=output, stderr=subprocess.STDOUT, start_new_session=True)

        def state():
            reply = subprocess.run(['qs', 'ipc', '-p', str(probe.probe), 'call', 'idleCommands', 'state'], env=env,
                                   capture_output=True, text=True, timeout=20)
            return json.loads(reply.stdout) if reply.returncode == 0 else {}

        def actions():
            path = work / 'actions'
            return path.read_text().splitlines() if path.exists() else []

        def wait(observe, what):
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                value = observe()
                if value:
                    return value
                assert shell.poll() is None, f'{case}: the shell ended\n{log.read_text(errors="replace")[-4000:]}'
                time.sleep(0.1)
            raise AssertionError(f'{case}: never observed: {what}; {actions()}\n{log.read_text(errors="replace")[-4000:]}')

        try:
            wait(lambda: state().get('ready'), 'idle monitoring')
            wait(lambda: 'built-in suspend' in actions(), 'the last idle action')
            # Nothing may come twice while the session stays idle.
            seconds = state()['seconds']
            assert seconds > 0, 'the session is not idle'
            wait(lambda: state().get('seconds', 0) >= seconds + 3, 'more idle time')
            assert actions() == expected, f'{case}: {actions()}'
            assert state()['lock'] == lock, f'{case}: {state()}'
            errors = [line for line in log.read_text(errors='replace').splitlines() if any(name in line for name in QML_ERRORS)]
            assert not errors, errors
            print(f'PASS {case}: {actions()}', flush=True)
        finally:
            stop(shell)
            probe.close()


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    require_disk_backed_paths(ROOT, os.environ['TMPDIR'])
    prehook = lambda command: "sh -lc '" + command + "'"
    run('saved commands', {}, ['old screenOff', 'built-in screenOff', 'old suspend', 'built-in suspend'], prehook(note('old lock')))
    run('newer handlers', {name + 'Action': {'command': note('new ' + name), 'exclusive': False} for name in ('screenOff', 'lock', 'suspend')},
        ['new screenOff', 'built-in screenOff', 'new suspend', 'built-in suspend'], prehook(note('new lock')))


if __name__ == '__main__':
    main()
