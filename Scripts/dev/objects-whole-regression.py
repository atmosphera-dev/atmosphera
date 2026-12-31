#!/usr/bin/env python3
"""Objects keep their functions when Qt collects garbage while they are created, VM only.

Usage: python3 -B Scripts/dev/objects-whole-regression.py --workspace NEW_DISK_BACKED_DIR
Each entry file's real pragmas run a small shell. It creates a component while a
script in it allocates enough to start a collection, then looks at an object two
types deep. The control runs without the entry's line and must lose that object.
Qt's change for QTBUG-152364, after 6.12.1, should end the fault itself. The control
then loses nothing and fails, and the line can be reconsidered.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from fixture_profile import isolated_profile, without_compositors
from presentation_harness import (
    add_execution_arguments, check_execution_paths, remaining_budget,
    run_harness, write_receipt,
)

ENTRIES = ('shell.qml', 'Quickshell/atmosphera-lockscreen/shell.qml',
           'Quickshell/atmosphera-emergency-lock/shell.qml')
VARIABLE = 'QV4_GC_TIMELIMIT'
LINE = f'//@ pragma Env {VARIABLE}=0'
CASES = ('entry', 'no-line')
CREATIONS = 5
REPORT = 'OBJECTS_WHOLE '
FILES = {
    # A binding here would be evaluated right after the creation, and that alone keeps the object.
    'Inner.qml': '''import QtQuick
QtObject {
  property var value: null
  function work() { return true; }
}
''',
    'Middle.qml': '''import QtQuick
Item {
  function innerIsWhole() { return typeof inner.work === "function"; }
  Inner { id: inner }
}
''',
    'Outer.qml': '''import QtQuick
Item {
  function innerIsWhole() { return middle.innerIsWhole(); }
  Middle { id: middle }
  Pressure {}
}
''',
    'Pressure.qml': '''import QtQuick
import "pressure.js" as Script
Item { property int count: Script.count }
''',
    # Not a library, so it runs for each Pressure, in the middle of the creation around it.
    # Its objects stay in registers: stored ones would fill the collector's stack, and Qt
    # works off a full stack at once.
    'pressure.js': '''var count = (function (n) { for (var i = 0; i < n; i++) ({ i: i }); return n; })(8000000);
''',
}
SHELL = '''
import QtQuick
import Quickshell
import Quickshell.Io
ShellRoot {
  // Not functions of ShellRoot. Qt would then mark ShellRoot last, and with it again all
  // objects below it.
  Item {
    id: owner
    property Component window: Item {
      function innerIsWhole() { return outer.innerIsWhole(); }
      Outer { id: outer }
    }
    signal held()
    // The rest of an application, which takes several slices to mark. Only a connected
    // handler refers to it, so Qt marks it after ShellRoot and before the objects in creation.
    function fill(): void {
      const lists = [];
      for (let i = 0; i < 20000; i++) {
        const list = [];
        for (let j = 0; j < 100; j++)
          list.push({ j: j });
        lists.push(list);
      }
      owner.held.connect(() => lists);
    }
    function lost(): int {
      let count = 0;
      for (let i = 0; i < CREATIONS; i++) {
        gc();
        const item = owner.window.createObject(owner);
        gc();  // ends the collection that began during the creation
        if (!item.innerIsWhole())
          count++;
        item.destroy();
      }
      return count;
    }
  }
  Process {
    running: true
    command: ["python3", "-c", "import os; print('VARIABLE' in os.environ)"]
    stdout: StdioCollector {
      onStreamFinished: {
        owner.fill();
        console.log("REPORT" + JSON.stringify({ lost: owner.lost(), child: text.trim() }));
        Qt.quit();
      }
    }
  }
}
'''.replace('CREATIONS', str(CREATIONS)).replace('VARIABLE', VARIABLE).replace('REPORT', REPORT)


def pragma_lines(entry, case):
    """The entry's own pragmas; the control leaves out only the collector's line."""
    lines = [line for line in entry.read_text().splitlines() if line.startswith('//@ pragma')]
    return '\n'.join(line for line in lines if case == 'entry' or line != LINE)


def outcome(log, case, exit_code):
    """The entry loses nothing, the control something, and no child program gets the variable."""
    reports = [json.loads(line.split(REPORT, 1)[1]) for line in log.splitlines() if REPORT in line]
    report = reports[0] if len(reports) == 1 else dict(lost=None, child=None)
    # A child that prints nothing, because it failed, has not said that the variable is absent.
    lost = report['lost']
    right = lost == 0 if case == 'entry' else bool(lost)
    return dict(passed=exit_code == 0 and right and report['child'] == 'False',
                lost=lost, creations=CREATIONS, child_has_variable=report['child'], exit_code=exit_code)


def selftest(work):
    entry = work / 'entry.txt'
    entry.write_text(f'// text\n//@ pragma Env OTHER=1\n{LINE}\nimport Quickshell\n')
    assert pragma_lines(entry, 'entry') == f'//@ pragma Env OTHER=1\n{LINE}'
    assert pragma_lines(entry, 'no-line') == '//@ pragma Env OTHER=1'
    whole, lost, leaked, silent = (f'DEBUG qml: {REPORT}{json.dumps(report)}\n' for report in (
        dict(lost=0, child='False'), dict(lost=2, child='False'), dict(lost=0, child='True'), dict(lost=0, child='')))
    assert outcome(whole, 'entry', 0)['passed'] and outcome(lost, 'no-line', 0)['passed']
    assert not outcome(lost, 'entry', 0)['passed'] and not outcome(whole, 'no-line', 0)['passed']
    assert not outcome(leaked, 'entry', 0)['passed'] and not outcome(whole, 'entry', 1)['passed']
    assert not outcome(silent, 'entry', 0)['passed']
    assert not outcome('', 'entry', 0)['passed'] and not outcome('', 'no-line', 0)['passed']
    print('PASS oracle-and-pragma-unit-controls', flush=True)


def session(source, work):
    rows = []
    for index, name in enumerate(ENTRIES):
        for case in CASES:
            folder = work / f'{index}-{case}'
            (folder / 'shell').mkdir(parents=True)
            env = isolated_profile(folder / 'profile', home=True)
            for file, text in FILES.items():
                (folder / 'shell' / file).write_text(text)
            (folder / 'shell/shell.qml').write_text(pragma_lines(source / name, case) + '\n' + SHELL)
            result = subprocess.run(['qs', '-p', str(folder / 'shell'), '--no-color'], env=env,
                                    capture_output=True, text=True, timeout=min(120, remaining_budget()))
            (folder / 'shell.log').write_text(result.stdout + result.stderr)
            rows.append(dict(entry=name, case=case, **outcome(result.stdout + result.stderr, case, result.returncode)))
            print(json.dumps(rows[-1]), flush=True)
    (work / 'cases.json').write_text(json.dumps(rows, indent=2) + '\n')
    return 0 if all(row['passed'] for row in rows) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--session', action='store_true', help=argparse.SUPPRESS)
    add_execution_arguments(parser)
    args = parser.parse_args()
    # The harness starts its child in the workspace; relative paths would move.
    args.source, args.workspace = args.source.resolve(), args.workspace.resolve()
    check_execution_paths(parser, args.workspace, source=args.source)
    if args.session:
        return session(args.source, args.workspace)
    args.workspace.mkdir()
    selftest(args.workspace)
    env = without_compositors(isolated_profile(args.workspace / 'profile', home=True))
    # A caller's own setting must not decide the control.
    env.pop(VARIABLE, None)
    runtime = args.workspace / 'run'
    runtime.mkdir(mode=0o700)
    env.update(XDG_RUNTIME_DIR=str(runtime), QT_QPA_PLATFORM='offscreen', QT_FORCE_STDERR_LOGGING='1')
    execution = run_harness([sys.executable, '-B', str(Path(__file__).resolve()), '--session',
                             '--source', str(args.source), '--workspace', str(args.workspace)],
                            args.workspace, env, args.budget)
    cases = args.workspace / 'cases.json'
    rows = json.loads(cases.read_text()) if cases.exists() else []
    receipt = dict(passed=len(rows) == len(ENTRIES) * len(CASES) and all(row['passed'] for row in rows), cases=rows)
    write_receipt(args.workspace, receipt, execution)
    print(json.dumps(receipt, indent=2))
    return 0 if receipt['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
