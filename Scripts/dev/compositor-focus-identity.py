#!/usr/bin/env python3
"""The shell's focused window is niri's, as real windows open, gain focus and close.

Runs on the assigned launcher VM console with the guest-only probe. Every step
compares niri's own focused window with each shell view that consumers read:
CompositorService.focusedWindowId, getFocusedWindow(), the focused title and
each window row's isFocused flag (exactly one row, the native one).

The probe also records every facade notification synchronously inside its
callback (windowListChanged, activeWindowChanged, focus property changes, a
title binding): each record must be coherent, and a newly opened (focused)
window must never be published as present but unfocused.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import traceback

from fixture_receipts import receipt_run, stage_progress, stage_receipt
from fixture_resources import FixtureResources
from launcher_paste_support import TargetWindow
from launcher_workspace import ROOT


def normalize_window_id(value):
    """niri's integer or the shell's decimal string as one text; None stays None."""
    if value is None:
        return None
    if type(value) is str and value.isascii() and value.isdecimal():
        value = int(value)
    if type(value) is not int or not 0 <= value < 2 ** 64:
        raise ValueError(f'not a window id: {value!r}')
    return str(value)


def focus_checks(windows, shell):
    """Compare niri's windows, by id, with every shell view of the focus."""
    focused = [w for w in windows.values() if w['is_focused']]
    assert len(focused) <= 1, focused
    expected = focused[0] if focused else None
    expected_id = normalize_window_id(expected['id']) if expected else None
    flagged = [normalize_window_id(r['id']) for r in shell['rows'] if r['isFocused']]
    checks = dict(
        rows_match_native=sorted(normalize_window_id(r['id']) for r in shell['rows']) == sorted(map(normalize_window_id, windows)),
        get_focused_window=normalize_window_id((shell['focused'] or {}).get('id')) == expected_id,
        title=shell['title'] == (expected['title'] if expected else ''),
        one_flagged_row=flagged == ([expected_id] if expected else []))
    # Absent only on sources predating the id owner; such a run cannot pass.
    if shell['focusedWindowId'] != 'absent':
        checks['focused_window_id'] = normalize_window_id(shell['focusedWindowId']) == expected_id
    return expected, checks


@receipt_run
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--label', required=True)
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location('keys', Path(__file__).with_name('launcher-key-owner-e2e.py'))
    keys = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(keys)
    flow = keys.flow
    flow.boundary()
    with keys.probe_session():
        output = ROOT / 'evidence' / args.label
        output.mkdir()
        targets = {}
        cases = []
        stage_progress(output / 'result.json', cases)

        def state(name):
            return targets[name].state()

        def native():
            return {w['id']: w for w in flow.windows()}

        def by_title(title):
            return next(w for w in native().values() if w['title'] == title)

        def open_window(name):
            targets[name] = TargetWindow(resources, output / name, 'Focus ' + name)
            flow.wait(lambda: state(name) and state(name)['active'], 10)
            return flow.wait(lambda: next((w for w in native().values() if w['title'] == 'Focus ' + name and w['is_focused']), None), 10)

        def close_window(name):
            window = by_title('Focus ' + name)
            flow.command(['niri', 'msg', 'action', 'close-window', '--id', str(window['id'])])
            targets.pop(name).closed()
            flow.wait(lambda: window['id'] not in native(), 10)

        def focus_window(name):
            window = by_title('Focus ' + name)
            flow.command(['niri', 'msg', 'action', 'focus-window', '--id', str(window['id'])])
            flow.wait(lambda: native()[window['id']]['is_focused'] and state(name)['active'], 10)

        def workspace(direction, focused):
            flow.command(['niri', 'msg', 'action', 'focus-workspace-' + direction])
            flow.wait(lambda: any(w['is_focused'] for w in native().values()) == focused, 10)

        def agreement():
            windows = native()
            shell = json.loads(keys.ipc('focusIdentity'))
            expected, checks = focus_checks(windows, shell)
            return dict(native_focused=expected and dict(id=expected['id'], title=expected['title']),
                        shell=shell, checks=checks, agrees=all(checks.values()))

        def step(name, action, opened=None):
            row = dict(name=name)
            try:
                keys.ipc('takeFocusNotifications')
                action()
                latest = None
                def agrees():
                    nonlocal latest
                    latest = agreement()
                    return latest['agrees']
                try:
                    flow.wait(agrees, 5)
                except AssertionError:
                    pass
                notifications = json.loads(keys.ipc('takeFocusNotifications'))
                incoherent = [n for n in notifications if not n['coherent']]
                title = 'Focus ' + opened if opened else None
                unfocused_new = [n for n in notifications if title and any(r['title'] == title and not r['isFocused'] for r in n['rows'])]
                row.update(latest, notifications=notifications, incoherent_notifications=len(incoherent),
                           opened_published_unfocused=len(unfocused_new),
                           passed=latest['agrees'] and not incoherent and not unfocused_new)
            except Exception as error:
                row.update(passed=False, error=repr(error), traceback=traceback.format_exc())
            cases.append(row)
            stage_progress(output / 'result.json', cases)
            print(name, 'PASS' if row['passed'] else 'FAIL', json.dumps(row.get('checks', row.get('error'))),
                  'incoherent', row.get('incoherent_notifications'), 'opened-unfocused', row.get('opened_published_unfocused'),
                  sorted({n['signal'] for n in row.get('notifications', []) if not n['coherent']}), flush=True)

        with FixtureResources() as resources:
            assert not flow.windows(), 'Preserve unexpected windows; run on an empty console desktop'
            keys.closed()
            step('initial-no-window', lambda: None)
            step('open-a', lambda: open_window('A'), 'A')
            step('open-b-while-a-focused', lambda: open_window('B'), 'B')
            step('open-c-while-b-focused', lambda: open_window('C'), 'C')
            step('focus-a', lambda: focus_window('A'))
            step('focus-already-focused-a', lambda: focus_window('A'))
            step('close-other-b', lambda: close_window('B'))
            step('focus-c', lambda: focus_window('C'))
            step('focus-none-empty-workspace', lambda: workspace('down', False))
            step('return-to-workspace', lambda: workspace('up', True))
            step('close-other-a', lambda: close_window('A'))
            step('open-d-while-c-focused', lambda: open_window('D'), 'D')
            step('close-focused-d', lambda: close_window('D'))
            step('close-last-c', lambda: close_window('C'))
        owner = all('focused_window_id' in c.get('checks', {}) for c in cases)
        result = dict(passed=len(cases) == 14 and owner and all(c['passed'] for c in cases), complete=len(cases) == 14,
                      focused_window_id_published=owner, cases=cases)
        stage_receipt(output / 'result.json', result)
        return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
