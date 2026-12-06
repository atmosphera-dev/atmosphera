#!/usr/bin/env python3
"""Assert exact action bytes from the installed niriqml, using a private IPC peer."""
import argparse
import json
import os
from pathlib import Path
import socketserver
import subprocess
import tempfile
import threading
import time

from fixture_profile import isolated_profile
from niri_same_row_cases import CASES
from workspace_guard import require_disk_backed_paths


HI = 9007199254740993
LO = 9007199254740992


def window(id):
    return dict(id=id, workspace_id=LO, title=str(id), app_id='fixture', is_focused=id == HI,
                is_floating=False, is_urgent=False, layout=dict(tile_size=[800, 600],
                                                              window_size=[800, 600], window_offset_in_tile=[0, 0]))


def workspace(id, idx):
    return dict(id=id, idx=idx, name=None, output='Virtual-1', is_active=idx == 1,
                is_focused=idx == 1, is_urgent=False, active_window_id=HI if idx == 1 else None)


def positioned(state, workspace_id, focused_id):
    columns, _ = state
    rows = []
    for col, ids in enumerate(columns, 1):
        for tile, id in enumerate(ids, 1):
            row = dict(window(id), workspace_id=workspace_id, is_focused=id == focused_id)
            row['layout']['pos_in_scrolling_layout'] = [col, tile]
            rows.append(row)
    return rows


def layout_rows(scenario, state):
    if scenario.get('cross'):
        return state
    return {LO: state, 0: ([], None)}, LO, state[1]


def positioned_windows(scenario, state):
    rows, _, focused_id = layout_rows(scenario, state)
    return [window for id, layout in rows.items() for window in positioned(layout, id, focused_id)]


def positioned_workspaces(scenario, state):
    rows, focused, _ = layout_rows(scenario, state)
    return [dict(workspace(id, i), active_window_id=layout[1], is_focused=id == focused, is_active=id == focused)
            for i, (id, layout) in enumerate(rows.items(), 1)]


def confirms_each_action(history):
    confirming = []
    for request in history:
        if isinstance(request, dict) and 'Action' in request:
            if 'Windows' not in confirming or 'Workspaces' not in confirming:
                return False
            confirming = []
        elif request in ('Windows', 'Workspaces'):
            confirming.append(request)
    return 'Windows' in confirming and 'Workspaces' in confirming


class Peer(socketserver.StreamRequestHandler):
    def send(self, payload):
        self.wfile.write(json.dumps(payload).encode() + b'\n')

    def confirm_move_selection(self, case):
        with self.server.lock:
            state = self.server.layout
            retire = case['qml'].get('retireConfirmation') and bool(self.server.actions)
        if retire:
            self.server.retire.set()
            # The fixture releases this reply only after observing an unready snapshot.
            if not self.server.release.wait(8):
                return
        self.send({'Ok': {'Workspaces': positioned_workspaces(case, state)}})

    def handle(self):
        for line in self.rfile:
            request = json.loads(line)
            scenario = self.server.scenario
            same_row = CASES.get(scenario)
            retire_confirmation = same_row and same_row['qml'].get('retireConfirmation')
            if same_row and same_row.get('cross'):
                with self.server.lock:
                    self.server.history.append(request)
            if request == 'EventStream':
                with self.server.lock:
                    self.server.streams += 1
                    first = self.server.streams == 1
                if not first and self.server.scenario in ('overview', 'spawn'):
                    # Keep the replacement stream unready while request sockets work.
                    self.server.spawned.wait(3)
                self.send({'Ok': 'Handled'})
                workspaces = [workspace(LO, 1), workspace(0, 2)]
                if same_row:
                    workspaces = positioned_workspaces(same_row, same_row['initial'])
                rows = positioned_windows(same_row, same_row['initial']) if same_row else [window(HI), window(0)]
                self.send({'WorkspacesChanged': {'workspaces': workspaces}})
                self.send({'WindowsChanged': {'windows': rows}})
                self.send({'OverviewOpenedOrClosed': {'is_open': False}})
                self.send({'ConfigLoaded': {'failed': False}})
                self.send({'CastsChanged': {'casts': []}})
                if first and (retire_confirmation or self.server.scenario in ('overview', 'spawn', 'edge')):
                    if not self.server.retire.wait(8):
                        return
                    if self.server.scenario == 'overview':
                        for opened in (True, False, True):
                            self.send({'OverviewOpenedOrClosed': {'is_open': opened}})
                            time.sleep(.15)
                    return
                continue
            if request == 'Version':
                self.send({'Ok': {'Version': '26.04.0'}})
                continue
            if request == 'Outputs':
                self.send({'Ok': {'Outputs': {}}})
                continue
            if request == 'Workspaces':
                if same_row:
                    self.confirm_move_selection(same_row)
                    continue
                if not self.server.retire.is_set():
                    self.server.retire.set()
                    if self.server.scenario == 'edge':
                        # Release only after the client observes the new ready generation.
                        if not self.server.release.wait(8):
                            return
                self.send({'Ok': {'Workspaces': [workspace(LO, 1), workspace(0, 2)]}})
                continue
            if request == 'Windows':
                if same_row:
                    if retire_confirmation and self.server.retire.is_set():
                        self.server.release.set()
                    with self.server.lock:
                        state = self.server.prior_layout or self.server.layout
                        self.server.prior_layout = None
                    self.send({'Ok': {'Windows': positioned_windows(same_row, state)}})
                    continue
                self.server.release.set()
                with self.server.lock:
                    moves = sum('MoveWindowToWorkspace' in row for row in self.server.actions)
                rows = [window(0)]
                if self.server.scenario != 'actions' or moves != 2:
                    rows.append(dict(window(HI), workspace_id=0 if moves >= 3 else LO))
                self.send({'Ok': {'Windows': rows}})
                continue
            action = request.get('Action') if isinstance(request, dict) else None
            if same_row and action:
                with self.server.lock:
                    i = len(self.server.actions)
                    self.server.actions.append(action)
                    steps = same_row['steps']
                    if i >= len(steps) or action != steps[i][0]:
                        self.send({'Err': 'unexpected action'})
                        continue
                    effect = steps[i][1]
                    if isinstance(effect, str):
                        self.send({'Err': effect})
                        continue
                    if same_row['delayed']:
                        self.server.prior_layout = self.server.layout
                    self.server.layout = effect
                self.send({'Ok': 'Handled'})
                continue
            if action:
                with self.server.lock:
                    prior_moves = sum('MoveWindowToWorkspace' in row for row in self.server.actions)
                    self.server.actions.append(action)
                if 'MoveWindowToWorkspace' in action and not prior_moves:
                    self.send({'Err': 'fixture rejection'})
                    continue
                if 'Spawn' in action:
                    self.server.spawned.set()
            self.send({'Ok': 'Handled'})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--scenario', choices=('actions', 'overview', 'spawn', 'edge', *CASES), default='actions')
    args = parser.parse_args()
    source, output = args.source.resolve(), args.output.resolve()
    require_disk_backed_paths(source, output, os.environ.get('TMPDIR', ''))
    output.mkdir()
    same_row = CASES.get(args.scenario)
    template = Path(__file__).parent / 'fixtures' / ('niri-same-row-wire.qml.in' if same_row else 'niri-action-wire.qml.in')
    with tempfile.TemporaryDirectory(prefix='wire-') as temp, tempfile.NamedTemporaryFile(
            mode='w', suffix='.qml', prefix='WireFixture-', dir=source) as entry:
        entry.write(template.read_text().replace('@CASE@', json.dumps(same_row['qml'])) if same_row else
                    template.read_text().replace('@SCENARIO@', args.scenario))
        entry.flush()
        path = str(Path(temp) / 'socket')
        env = dict(isolated_profile(output), NIRI_SOCKET=path, XDG_CURRENT_DESKTOP='niri',
                   QT_QPA_PLATFORM='wayland', ATMOSPHERA_LOCKSCREEN='1')
        for selector in ('LABWC_PID', 'HYPRLAND_INSTANCE_SIGNATURE', 'SWAYSOCK'):
            env.pop(selector, None)
        with socketserver.ThreadingUnixStreamServer(path, Peer) as peer:
            peer.lock = threading.Lock()
            peer.actions = []
            peer.history = []
            peer.scenario = args.scenario
            peer.layout = same_row['initial'] if same_row else None
            peer.prior_layout = None
            peer.streams = 0
            peer.retire, peer.release, peer.spawned = (threading.Event() for _ in range(3))
            worker = threading.Thread(target=peer.serve_forever)
            worker.start()
            try:
                with (output / 'shell.log').open('x') as log:
                    process = subprocess.run(['timeout', '--kill-after=3', '15', 'qs', '-p', entry.name, '--no-color'],
                                             env=env, cwd=source, stdout=log, stderr=subprocess.STDOUT, timeout=20)
            finally:
                peer.retire.set()
                peer.release.set()
                peer.spawned.set()
                peer.shutdown()
                worker.join()
            actual = peer.actions
    expected_move = {'MoveWindowToWorkspace': {'window_id': HI, 'reference': {'Id': 0}, 'focus': False}}
    single = [{'FocusWindow': {'id': HI}}, {'CloseWindow': {'id': 0}},
              {'FocusWorkspace': {'reference': {'Id': 0}}}]
    ordered = [row for row in actual if 'MoveWindowToWorkspace' in row or 'MoveWorkspaceToIndex' in row]
    unordered = [row for row in actual if row not in ordered]
    expected_order = [expected_move] * 3 + [{'MoveWorkspaceToIndex': {'index': 1, 'reference': {'Id': 0}}}]
    marker = 'NIRI_ACTION_WIRE_RESULT|true|' in (output / 'shell.log').read_text()
    if args.scenario == 'actions':
        wire_matches = ordered == expected_order and len(unordered) == len(single) and all(row in unordered for row in single)
    elif same_row:
        wire_matches = actual == [row[0] for row in same_row['steps']]
        if same_row.get('cross') and actual:
            wire_matches = wire_matches and confirms_each_action(peer.history)
    else:
        wire_matches = actual == ([{'Spawn': {'command': ['fixture-spawn']}}] if args.scenario == 'spawn' else [])
    passed = marker and process.returncode == 0 and wire_matches
    result = dict(passed=passed, exit_code=process.returncode, actions=actual)
    if same_row and same_row.get('cross'):
        result['requests'] = peer.history
    (output / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
