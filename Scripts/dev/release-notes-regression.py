#!/usr/bin/env python3
"""Check that release notes of any length open without blocking the shell.

Run inside a VM with a Wayland session. The real changelog is opened in a
private profile: the whole of it in Settings > About, and what an update from an
older release shows. The shell has to answer IPC after each opening, lay out only
what is near the visible part, and in the end look like the text in one piece.
With all of it visible at once, IPC calls and timers are answered before the last
piece is laid out. The scroll view cases have a height at which the room for the scroll bar
decides whether it is needed.
"""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

from fixture_profile import isolated_profile, without_compositors

FIXTURE = Path(__file__).with_name('fixtures') / 'release-notes.qml'
ERRORS = re.compile(r'TypeError|ReferenceError|Binding loop|polish\(\) loop|Cannot assign|is not a type')
# "qs ipc" also ends with 0 when the function is missing or threw.
REPLIES = re.compile(r'answered|not yet|started|\d+ of \d+')
CASES = {
    'settings': ('settings', ''),
    'one-release': ('dialog', '0.15.8'),
    'many-releases': ('dialog', '0.9.0'),
    'everything': ('everything', ''),
    'following': ('following', ''),
    'fitting': ('fitting', ''),
    'kept': ('kept', ''),
    'bounds': ('bounds', ''),
}


def call(entry, env, function):
    """One IPC call. It ends when it is answered or the shell is gone; only the case has a limit."""
    result = subprocess.run(['qs', 'ipc', '-p', str(entry), 'call', 'notes', function], env=env, capture_output=True, text=True)
    reply = result.stdout.strip()
    answered = result.returncode == 0 and REPLIES.fullmatch(reply)
    return reply if answered else None, f'exit {result.returncode} {(result.stderr or result.stdout).strip()}'


def talk(process, entry, env, log, scenario):
    """Call the shell until its case ends. Once it has answered, a call it doesn't answer is a failure."""
    up, following = False, 'start' if scenario == 'everything' else 'answer'
    while process.poll() is None:
        reply, problem = call(entry, env, following)
        if reply is None:
            ended = re.search(r'NOTES_(PASS|FAIL)', log.read_text(errors='replace')) or process.poll() is not None
            if up and not ended:
                return [f'the shell did not answer {following}: {problem}']
        else:
            up = True
            if reply == 'started':
                following = 'progress'
                continue  # The next call has to be answered while the notes are laid out.
        time.sleep(.2)
    return []


def run_case(shell, work, scenario, since, limit):
    work.mkdir()
    runtime = work / 'runtime'
    runtime.mkdir(mode=0o700)
    display = Path(os.environ['XDG_RUNTIME_DIR']) / os.environ['WAYLAND_DISPLAY']
    env = without_compositors(isolated_profile(work / 'profile', home=True)) | {
        'NOTES_CASE': scenario, 'NOTES_SINCE': since, 'XDG_RUNTIME_DIR': str(runtime), 'WAYLAND_DISPLAY': str(display),
        'QT_FORCE_STDERR_LOGGING': '1', 'QT_QPA_PLATFORM': 'wayland'}
    entry = shell / 'release-notes-probe.qml'
    log = work / 'run.log'
    with log.open('w') as output:
        process = subprocess.Popen(['dbus-run-session', '--', 'timeout', '--signal=KILL', str(limit),
                                    'qs', '--no-color', '-n', '-p', str(entry)],
                                   env=env, stdout=output, stderr=subprocess.STDOUT)
        unanswered = talk(process, entry, env, log, scenario)
        process.wait()
    stuck = process.returncode in (-9, 124, 137)
    text = log.read_text(errors='replace')
    steps = re.findall(r'NOTES_STEP\|(\S+)', text)
    problems = unanswered + re.findall(r'NOTES_FAIL\|(.*)', text) + sorted(set(line for line in text.splitlines() if ERRORS.search(line)))
    if stuck:
        problems.append(f'stopped answering after {steps[-1] if steps else "the start"}')
    if not problems and f'NOTES_PASS|{scenario}' not in text:
        problems.append(f'ended early with {process.returncode}: {log}')
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--work', required=True, type=Path, help='a new directory')
    parser.add_argument('--case', action='append', choices=CASES)
    parser.add_argument('--limit', type=int, default=120, help='seconds after which a case counts as stuck')
    args = parser.parse_args()
    work = args.work.resolve()
    work.mkdir()
    shell = work / 'shell'
    shutil.copytree(args.source, shell, symlinks=True, ignore=shutil.ignore_patterns('.git', '.envrc', '__pycache__'))
    shutil.copyfile(FIXTURE, shell / 'release-notes-probe.qml')
    failed = 0
    for name in args.case or CASES:
        problems = run_case(shell, work / name, *CASES[name], args.limit)
        failed += bool(problems)
        print(f'[{"FAIL" if problems else "PASS"}] {name}' + ''.join(f'\n    {problem}' for problem in problems), flush=True)
    return int(bool(failed))


if __name__ == '__main__':
    raise SystemExit(main())
