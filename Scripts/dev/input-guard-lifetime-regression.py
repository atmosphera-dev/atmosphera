#!/usr/bin/env python3
"""Check NInputGuard's focus behavior and that it works from creation to destruction, VM only.

Usage: python3 -B Scripts/dev/input-guard-lifetime-regression.py --workspace /guest/disk/fresh-run
"""
from fixture_steps import check, parse_args, place_fixture, run_steps

# The second run splits every garbage collection into many small steps.
RUNS = (('default', {}), ('small-collection-steps', dict(QV4_GC_TIMELIMIT='1')))
STORED = ('queueFocus', 'keyboardEligible', 'updateSuppression', 'rememberFocus', 'settleFocus', 'updateOwnership')


def make_clearable(guard):
    """Let the fixture clear a guard. Qt does it too rarely and can't be told to: then the
    values read as nothing, and the functions can't be called."""
    text = guard.read_text()
    token = '  readonly property var _lifetime: ({'
    if text.count(token) != 1:
        raise ValueError('unexpected guard source: _lifetime')
    text = text.replace(token, '  property bool cleared: false\n'
                        '  readonly property var _lifetime: cleared ? undefined : _token\n'
                        '  readonly property var _token: ({')
    for name in STORED:
        head = f'  function {name}() {{\n'
        if text.count(head) != 1:
            raise ValueError(f'unexpected guard source: {name}')
        text = text.replace(head, head + f'    if (cleared)\n      throw new TypeError("{name} is not a function");\n')
    guard.write_text(text)


def main():
    args = parse_args(__doc__)
    place_fixture(args.shell, 'HeldObjects.qml')
    passed = True
    for name, env in RUNS:
        receipt, _log = run_steps(args, name, 'input-guard-lifetime.qml', {}, env=env)
        passed = receipt['passed'] and passed
    make_clearable(args.shell / 'Widgets/NInputGuard.qml')
    receipt, log = run_steps(args, 'cleared', 'input-guard-cleared.qml', {})
    # Only the turn that was due in a guard still in use says so.
    warned = check('a cleared guard in use is reported', log.count('Qt cleared a guard') == 1, log.count('Qt cleared a guard'))
    passed = receipt['passed'] and warned and passed
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
