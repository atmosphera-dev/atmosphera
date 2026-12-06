"""Scripted state/action pairs for the niri action-wire fixture."""

W, WS = 9007199254740993, 9007199254740992
A, B, C, D = 0, 1, 2, 3
DEST = 0  # Separate namespace from window IDs; both rows are on Virtual-1.


def action(name, **args):
    return {name: args}


focus = action('FocusWindow', id=W)
down, up = action('MoveWindowDown'), action('MoveWindowUp')
left = action('ConsumeOrExpelWindowLeft', id=W)
right = action('ConsumeOrExpelWindowRight', id=W)
consume = action('ConsumeWindowIntoColumn')


def move(index):
    return action('MoveColumnToIndex', index=index)


def gap(anchor, workspace=WS):
    return dict(kind='gap', workspaceId=str(workspace), anchorId=None if anchor is None else str(anchor))


def stack(anchor, index, workspace=WS):
    return dict(kind='stack', workspaceId=str(workspace), anchorId=str(anchor), index=index)


def layout(columns, active):
    return (columns, active)


def case(initial, target, steps, observed, ok=True, delayed=False):
    columns, focused = observed
    position = next(([i, col.index(W) + 1] for i, col in enumerate(columns, 1) if W in col), [])
    return dict(initial=initial, steps=steps, delayed=delayed, qml=dict(windowId=str(W), target=target,
                result=[ok, not ok, dict(workspaceId=str(WS), posInScrollingLayout=position, focused=focused == W)]))


ACTIVE_WINDOW = object()


def two_rows(source, dest, focused_workspace, keyboard_focus=ACTIVE_WINDOW):
    rows = {WS: source, DEST: dest}
    focused_window = rows[focused_workspace][1] if keyboard_focus is ACTIVE_WINDOW else keyboard_focus
    return rows, focused_workspace, focused_window


def across(initial, target, steps, observed_workspace, observed_position, focused, ok=True, delayed=False,
           method='moveWindowToPosition'):
    return dict(initial=initial, steps=steps, delayed=delayed, cross=True,
                qml=dict(windowId=str(W), target=target, method=method, result=[ok, not ok,
                         dict(workspaceId=str(observed_workspace), posInScrollingLayout=observed_position,
                              focused=focused)]))


transfer = action('MoveWindowToWorkspace', window_id=W, reference={'Id': DEST}, focus=False)
singleton_start = two_rows(layout([[W], [D]], W), layout([[A], [B]], B), WS)
singleton_arrived = two_rows(layout([[D]], D), layout([[A], [B], [W]], B), WS)
singleton_activated = two_rows(layout([[D]], D), layout([[A], [B], [W]], W), DEST)
stacked_start = two_rows(layout([[D, W]], D), layout([[A, B], [C]], A), WS)


CASES = {
    'row-singleton-gap': case(layout([[A], [W], [B]], A), gap(B), [
        (focus, layout([[A], [W], [B]], W)), (move(3), layout([[A], [B], [W]], W)),
    ], layout([[A], [B], [W]], W)),
    'row-first-gap': case(layout([[A, W], [B]], W), gap(None), [
        (left, layout([[W], [A], [B]], W)),
    ], layout([[W], [A], [B]], W), delayed=True),
    'row-stacked-gap': case(layout([[A, W], [B], [C]], B), gap(C), [
        (right, layout([[A], [W], [B], [C]], B)),
        (focus, layout([[A], [W], [B], [C]], W)),
        (move(4), layout([[A], [B], [C], [W]], W)),
    ], layout([[A], [B], [C], [W]], W)),
    'row-reorder-down': case(layout([[A, W, B, C]], A), stack(A, 4), [
        (focus, layout([[A, W, B, C]], W)),
        (down, layout([[A, B, W, C]], W)), (down, layout([[A, B, C, W]], W)),
    ], layout([[A, B, C, W]], W)),
    'row-reorder-up': case(layout([[A, B, W]], W), stack(A, 1), [
        (up, layout([[A, W, B]], W)), (up, layout([[W, A, B]], W)),
    ], layout([[W, A, B]], W)),
    'row-adjacent-append': case(layout([[W], [A, B]], A), stack(A, 3), [
        (right, layout([[A, B, W]], A)), (focus, layout([[A, B, W]], W)),
    ], layout([[A, B, W]], W)),
    'row-active-target-append': case(layout([[A, B], [W, C]], B), stack(A, 3), [
        (consume, layout([[A, B, W], [C]], B)), (focus, layout([[A, B, W], [C]], W)),
    ], layout([[A, B, W], [C]], W)),
    'row-adjacent-stack': case(layout([[A], [B, W]], W), stack(A, 1), [
        (left, layout([[A], [W], [B]], W)),
        (left, layout([[A, W], [B]], W)), (up, layout([[W, A], [B]], W)),
    ], layout([[W, A], [B]], W)),
    'row-distant-singleton': case(layout([[A, B], [C], [W]], W), stack(A, 2), [
        (move(2), layout([[A, B], [W], [C]], W)),
        (left, layout([[A, B, W], [C]], W)), (up, layout([[A, W, B], [C]], W)),
    ], layout([[A, W, B], [C]], W)),
    'row-distant-stack': case(layout([[A, W], [B], [C, D]], B), stack(C, 1), [
        (right, layout([[A], [W], [B], [C, D]], B)),
        (focus, layout([[A], [W], [B], [C, D]], W)),
        (move(4), layout([[A], [B], [C, D], [W]], W)),
        (left, layout([[A], [B], [C, D, W]], W)),
        (up, layout([[A], [B], [C, W, D]], W)), (up, layout([[A], [B], [W, C, D]], W)),
    ], layout([[A], [B], [W, C, D]], W)),
    'row-noop-gap': case(layout([[A], [W], [B]], A), gap(A), [], layout([[A], [W], [B]], A)),
    'row-noop-stack': case(layout([[A, W, B]], A), stack(A, 2), [], layout([[A, W, B]], A)),
    'row-concurrent': case(layout([[A], [W], [B]], A), gap(B), [
        (focus, layout([[B], [W], [A]], W)),
    ], layout([[B], [W], [A]], W), ok=False),
    'row-error': case(layout([[A], [W], [B]], A), gap(B), [(focus, 'fixture rejection')],
                      layout([[A], [W], [B]], A), ok=False),
    'across-singleton-gap': across(singleton_start, gap(A, DEST), [
        (transfer, singleton_arrived), (focus, singleton_activated),
        (move(2), two_rows(layout([[D]], D), layout([[A], [W], [B]], W), DEST)),
    ], DEST, [2, 1], True),
    'across-stacked-stack': across(stacked_start, stack(A, 2, DEST), [
        (transfer, two_rows(layout([[D]], D), layout([[A, B], [W], [C]], A), WS)),
        (left, two_rows(layout([[D]], D), layout([[A, B, W], [C]], A), WS)),
        (focus, two_rows(layout([[D]], D), layout([[A, B, W], [C]], W), DEST)),
        (up, two_rows(layout([[D]], D), layout([[A, W, B], [C]], W), DEST)),
    ], DEST, [1, 2], True),
    'across-arrival-already-positioned': across(singleton_start, gap(B, DEST), [
        (transfer, singleton_arrived), (focus, singleton_activated),
    ], DEST, [3, 1], True),
    'across-layer-selection': across(singleton_start, gap(B, DEST), [
        (transfer, singleton_arrived),
        (focus, two_rows(layout([[D]], D), layout([[A], [B], [W]], W), DEST, keyboard_focus=None)),
    ], DEST, [3, 1], False),
    'across-layer-wrong-workspace': across(singleton_start, gap(B, DEST), [
        (transfer, singleton_arrived),
        # The two replies disagree: only the source workspace claims W is selected.
        (focus, two_rows(layout([[D]], W), layout([[A], [B], [W]], B), WS, keyboard_focus=None)),
    ], DEST, [3, 1], False, ok=False),
    'across-other-keyboard-focus': across(singleton_start, gap(B, DEST), [
        (transfer, singleton_arrived),
        (focus, two_rows(layout([[D]], D), layout([[A], [B], [W]], W), DEST, keyboard_focus=B)),
    ], DEST, [3, 1], False, ok=False),
    'across-other-final-keyboard-focus': across(singleton_start, gap(A, DEST), [
        (transfer, singleton_arrived), (focus, singleton_activated),
        (move(2), two_rows(layout([[D]], D), layout([[A], [W], [B]], W), DEST, keyboard_focus=B)),
    ], DEST, [2, 1], False, ok=False),
    'across-delayed-membership': across(singleton_start, gap(B, DEST), [
        (transfer, singleton_arrived), (focus, singleton_activated),
    ], DEST, [3, 1], True, delayed=True),
    'across-error': across(singleton_start, gap(B, DEST), [(transfer, 'fixture rejection')],
                           WS, [1, 1], True, ok=False),
    'across-concurrent': across(singleton_start, gap(A, DEST), [
        (transfer, two_rows(layout([[D]], D), layout([[B], [A], [W]], B), WS)),
    ], DEST, [3, 1], False, ok=False),
    'across-stale-anchor': across(singleton_start, stack(D, 1, DEST), [], WS, [1, 1], True, ok=False),
    'across-legacy-rejected': across(singleton_start, gap(B, DEST), [], WS, [1, 1], True, ok=False,
                                     method='moveWindowWithinWorkspace'),
}


def retired_confirmation_case():
    fixture = across(singleton_start, gap(B, DEST), [(transfer, singleton_arrived)],
                     DEST, [3, 1], False, ok=False)
    fixture['qml'].update(retireConfirmation=True, error='IPC state retired', result=[False, True, None])
    return fixture


CASES['across-retired-confirmation'] = retired_confirmation_case()
