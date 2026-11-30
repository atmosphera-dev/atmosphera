#!/usr/bin/env python3
"""Test confirmed same-workspace moves in a disposable VM's real niri session.

Run inside the guest with NIRI_SOCKET, WAYLAND_DISPLAY and a disk-backed TMPDIR.
Requires foot, Quickshell and NiriQml. Leave an empty workspace on the active output.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from fixture_profile import isolated_profile
from workspace_guard import require_disk_backed_paths


def niri(*args):
    return subprocess.check_output(['niri', 'msg', *map(str, args)], text=True, timeout=5)


def query(name):
    return json.loads(niri('-j', name))


def wait_for(check, label):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if value := check():
            return value
        time.sleep(.05)
    raise RuntimeError(label)


def positions(columns):
    return {name: [column, tile] for column, names in enumerate(columns, 1)
            for tile, name in enumerate(names, 1)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--no-layer', action='store_true', help='control: keep keyboard focus on a toplevel')
    args = parser.parse_args()
    source, output = args.source.resolve(), args.output.resolve()
    require_disk_backed_paths(source, output, os.environ.get('TMPDIR', ''))
    output.mkdir()

    workspace_list = query('workspaces')
    origin = next(ws for ws in workspace_list if ws['is_focused'])
    occupied = {row['workspace_id'] for row in query('windows')}
    ws = next(ws for ws in workspace_list if ws['output'] == origin['output'] and ws['id'] not in occupied)
    template = Path(__file__).with_name('fixtures') / 'niri-same-row-live.qml.in'
    env = dict(isolated_profile(output), NIRI_SOCKET=os.environ['NIRI_SOCKET'],
               XDG_CURRENT_DESKTOP='niri', QT_QPA_PLATFORM='wayland', ATMOSPHERA_LOCKSCREEN='1')
    children = []
    windows = {}

    def layout():
        rows = [row for row in query('windows') if row['workspace_id'] == ws['id']]
        return {next((key for key, val in windows.items() if val == row['id']), row['id']):
                row['layout']['pos_in_scrolling_layout'] for row in rows}

    def move_case(name, window, kind, anchor, index, expected):
        active = next(row for row in query('workspaces') if row['is_focused'])
        test = dict(windowId=str(windows[window]),
                    keyboardBefore=str(active['active_window_id']) if args.no_layer else None,
                    target=dict(kind=kind, workspaceId=str(ws['id']),
                                anchorId=str(windows[anchor]) if anchor else None, index=index))
        entry_contents = template.read_text().replace('@CASE@', json.dumps(test)).replace(
            '@CONTROL@', json.dumps(args.no_layer))
        log_path = output / f'{name}.log'
        with tempfile.NamedTemporaryFile(mode='w', prefix='LiveRow-', suffix='.qml', dir=source) as entry:
            entry.write(entry_contents)
            entry.flush()
            with log_path.open('x') as log:
                process = subprocess.run(['qs', '-p', entry.name, '--no-color'], cwd=source, env=env,
                                         stdout=log, stderr=subprocess.STDOUT, timeout=20)
        result = next((json.loads(line.partition('NIRI_LIVE_ROW|')[2])
                       for line in log_path.read_text().splitlines() if 'NIRI_LIVE_ROW|' in line), None)
        actual = layout()
        expected = positions(expected)
        wanted = dict(workspaceId=str(ws['id']), posInScrollingLayout=expected[window], focused=args.no_layer)
        if (process.returncode or result is None or not result['ok'] or result['observed'] != wanted
                or not args.no_layer and result['keyboardAfter'] is not None or actual != expected):
            raise RuntimeError(f'{name}: exit={process.returncode}, {result=}, {actual=}, {expected=}; {log_path}')
        print(f'{name}: {actual}', flush=True)

    try:
        niri('action', 'focus-workspace', ws['idx'])
        for key in 'ABCD':
            title = f'live-row-{os.getpid()}-{key}'
            children.append(subprocess.Popen(['foot', '--title', title, 'sleep', '120'],
                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            windows[key] = wait_for(lambda: next((row['id'] for row in query('windows')
                                                 if row['title'] == title), None), title)
        if layout() != positions('ABCD'):
            raise RuntimeError(f'Unexpected initial layout: {layout()}')
        niri('action', 'focus-window', '--id', windows['A'])
        wait_for(lambda: any(row['id'] == windows['A'] and row['is_focused'] for row in query('windows')),
                 'Window A did not take focus')
        move_case('left', 'D', 'gap', 'A', None, ['A', 'D', 'B', 'C'])
        move_case('right', 'D', 'gap', 'B', None, ['A', 'B', 'D', 'C'])
        move_case('first', 'D', 'gap', None, None, ['D', 'A', 'B', 'C'])
        move_case('last', 'D', 'gap', 'C', None, ['A', 'B', 'C', 'D'])
        move_case('into-stack', 'D', 'stack', 'B', 1, ['A', 'DB', 'C'])
        move_case('within-stack', 'D', 'stack', 'B', 2, ['A', 'BD', 'C'])
        move_case('out-of-stack', 'D', 'gap', None, None, ['D', 'A', 'B', 'C'])
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        niri('action', 'focus-workspace', origin['idx'])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
