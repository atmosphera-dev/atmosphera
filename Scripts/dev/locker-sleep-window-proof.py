#!/usr/bin/env python3
"""Guest-only controls of actual inhibitor closures, not native sleep evidence."""
import argparse
import ast
import json
import math
import os
from pathlib import Path
import secrets
from types import SimpleNamespace

from locker_test_support import require_guest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work', type=Path, required=True)
    args = parser.parse_args()
    source, work = require_guest(args.work, Path(__file__).resolve().parents[2])
    path = source / 'Scripts/python/locker-sleep-inhibitor.py'
    module = ast.parse(path.read_text())
    main_node = next(node for node in module.body
                     if isinstance(node, ast.FunctionDef) and node.name == 'main')
    helpers = [node for node in module.body if isinstance(node, ast.FunctionDef) and node.name != 'main']
    nodes = [node for node in main_node.body if isinstance(node, ast.FunctionDef) and node.name != 'emit']
    state_node = next(node for node in main_node.body if isinstance(node, ast.Assign)
                      and any(isinstance(target, ast.Name) and target.id == 'state' for target in node.targets))
    code = compile(ast.Module(body=[state_node, *helpers, *nodes], type_ignores=[]), str(path), 'exec')
    events, descriptors = [], []
    reader, writer = os.pipe()
    clock = [100.0]
    timers = {}
    scheduled = []
    event_delay = [0]

    def add_timer(delay, callback):
        source = len(scheduled) + 1
        scheduled.append(delay)
        timers[source] = callback
        return source

    def inhibit(*unused):
        fd = os.open('/dev/null', os.O_RDONLY)
        descriptors.append(fd)
        return SimpleNamespace(take=lambda: fd)

    def emit(event, **values):
        events.append(dict(event=event, **values))
        clock[0] += event_delay[0]

    env = dict(os=os, json=json, math=math, secrets=secrets,
        time=SimpleNamespace(monotonic=lambda: clock[0]), max_delay=5,
        sys=SimpleNamespace(stdin=SimpleNamespace(fileno=lambda: reader)),
        GLib=SimpleNamespace(IO_IN=1, SOURCE_REMOVE=False, timeout_add=add_timer, source_remove=timers.pop),
        loop=SimpleNamespace(quit=lambda: None),
        manager=SimpleNamespace(Inhibit=inhibit),
        emit=emit)
    exec(code, env)
    env['receive'].buffer = b''
    def receive(value):
        os.write(writer, (json.dumps(value) + '\n').encode())
        env['receive'](None, 1)
    def releases():
        return len([row for row in events if row['event'] == 'released'])
    results = []
    def record(scenario, passed):
        row = dict(scenario=scenario, passed=passed)
        results.append(row)
        print(json.dumps(row), flush=True)
    try:
        env['acquire']()
        record('awake-no-deadline', not timers)
        receive(dict(secure=True))
        env['prepare'](True)
        record('enter-armed-one-deadline', list(timers) == [1] and scheduled == [5000])
        first = next(row for row in reversed(events) if row['event'] == 'prepare').get('window')
        record('cached-before-window', bool(first) and releases() == 0)
        receive(dict(window='foreign', secure=True))
        record('foreign-window', releases() == 0)
        receive(dict(window=first, secure=False))
        record('negative-current-window', releases() == 0)
        for label, raw in (('malformed-json', b'{bad}\n'), ('non-object-json', b'1\n')):
            os.write(writer, raw)
            try:
                watching = env['receive'](None, 1)
            except (ValueError, AttributeError):
                watching = False
            record(label + '-retains-watch', watching is True and releases() == 0)
        receive(dict(window=first, secure=True))
        record('confirmed-current-window', releases() == 1)
        record('confirmed-cancelled-deadline', not timers)
        env['prepare'](False)
        env['prepare'](True)
        second = next(row for row in reversed(events) if row['event'] == 'prepare').get('window')
        record('new-window-withdraws-confirmation', bool(second) and second != first and releases() == 1)
        receive(dict(window=first, secure=True))
        record('previous-window-receipt', releases() == 1)
        env['prepare'](True)
        record('duplicate-prepare', next(row for row in reversed(events) if row['event'] == 'prepare').get('window') == second
               and list(timers) == [2] and len(scheduled) == 2)
        clock[0] += 5
        if timers:
            expire = timers.pop(2)
            record('deadline-is-one-shot', expire() is False and not timers)
        record('configured-expiry', releases() == 2 and any(row['event'] == 'unconfirmed' for row in events))
        env['prepare'](False)
        env['prepare'](True)
        record('active-before-resume', bool(timers))
        env['prepare'](False)
        record('resume-cancels-deadline', not timers)
        event_delay[0] = 0.125
        env['prepare'](True)
        record('remaining-window-before-eof', bool(timers) and scheduled[-1] == 4875)
        record('eof-cancels-deadline', env['receive'](None, 0) is False and not timers)
        record('expired-window-fires-immediately', env['deadline_delay_ms'](1, 2) == 0)
    finally:
        env['release']()
        os.close(reader)
        os.close(writer)
    (work / 'result.json').write_text(json.dumps(dict(results=results, events=events), indent=2))
    return 0 if all(row['passed'] for row in results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
