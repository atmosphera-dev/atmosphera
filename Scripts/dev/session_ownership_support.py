"""Stage one production service with stubbed neighbours and drive it in the VM.

Each case runs a small Quickshell config made of the real files under test and
stub singletons. Its QML reports CHECK rows; a step that never settles is a
failed row, not a hang. --source selects the tree, so a regression can be shown
failing on the parent commit.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from fixture_profile import without_shell_overrides
from workspace_guard import require_disk_backed_paths


QML_ERRORS = ('TypeError:', 'ReferenceError:', 'SyntaxError:', 'Failed to load configuration')

# Steps run in order. run() starts one, until() says it settled, then() checks.
SEQUENCE = r'''
import QtQuick
import Quickshell
import Quickshell.Io

Scope {
  id: root
  property var steps: []
  property int position: 0
  property real began: 0

  function check(name, ok, detail) {
    console.log("CHECK " + JSON.stringify({name: name, ok: ok === true, detail: detail === undefined ? null : detail}));
  }
  function equal(name, actual, expected) {
    const same = JSON.stringify(actual) === JSON.stringify(expected);
    check(name, same, same ? null : {actual: actual, expected: expected});
  }
  // A check that throws, as on a tree without the tested function, is a failed row.
  function finishStep(step) {
    try {
      step.then();
    } catch (error) {
      check(step.name + " runs", false, String(error));
    }
  }
  function advance() {
    while (position < steps.length) {
      const step = steps[position];
      if (!step.begun) {
        step.begun = true;
        began = Date.now();
        if (step.run)
          step.run();
      }
      const settled = !step.until || step.until();
      if (!settled && Date.now() - began < 20000)
        return;
      if (!settled)
        check(step.name + " settles", false);
      else if (step.then)
        finishStep(step);
      position++;
    }
    console.log("SEQUENCE_DONE");
    Qt.quit();
  }
  function shell(command, done) {
    const child = childComponent.createObject(root, {command: ["sh", "-c", command]});
    child.exited.connect(() => {
      const text = child.stdout.text;
      child.destroy();
      if (done)
        done(text);
    });
    child.running = true;
  }

  Component {
    id: childComponent
    Process { stdout: StdioCollector {} }
  }
  Timer {
    interval: 10
    repeat: true
    running: root.steps.length > 0
    onTriggered: root.advance()
  }
}
'''

LOGGER = '''pragma Singleton
import QtQuick
QtObject {
  property var lines: []
  function record(level, args) { lines = lines.concat([level + " " + Array.from(args).join(" ")]); }
  function d() { record("d", arguments); }
  function i() { record("i", arguments); }
  function w() { record("w", arguments); }
  function e() { record("e", arguments); }
}
'''


def arguments(description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('--source', type=Path, default=Path(__file__).resolve().parents[2])
    args = parser.parse_args()
    require_disk_backed_paths(args.source, os.environ['TMPDIR'])
    return args.source.resolve()


def stage(source, shell, files, stubs, entry):
    """Copy production files (a parent tree may lack some) and write the stubs."""
    for name in files:
        if (source / name).is_file():
            (shell / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / name, shell / name)
    for name, text in {'Sequence.qml': SEQUENCE, 'Commons/Logger.qml': LOGGER, **stubs, 'shell.qml': entry}.items():
        (shell / name).parent.mkdir(parents=True, exist_ok=True)
        (shell / name).write_text(text)


def environment(work, **extra):
    env = dict(without_shell_overrides(), QT_QPA_PLATFORM='offscreen', CASE_WORK=str(work), **extra)
    for name in ('HOME', 'XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_DATA_HOME', 'XDG_STATE_HOME'):
        directory = work / name.lower()
        directory.mkdir(exist_ok=True)
        env[name] = str(directory)
    return env


def report(case, output, returncode):
    rows = [json.loads(line.split('CHECK ', 1)[1]) for line in output.splitlines() if 'CHECK {' in line]
    for row in rows:
        print(('PASS ' if row['ok'] else 'FAIL ') + case + ': ' + row['name']
              + ('' if row['ok'] or row['detail'] is None else ' ' + json.dumps(row['detail'])), flush=True)
    errors = [line for line in output.splitlines() if any(error in line for error in QML_ERRORS)]
    complete = 'SEQUENCE_DONE' in output and returncode == 0
    if errors or not complete or not rows:
        print(f'FAIL {case}: exit {returncode}, complete {complete}, rows {len(rows)}', *(errors or output.splitlines()[-20:]), sep='\n  ')
        return False
    return all(row['ok'] for row in rows)


def run_case(case, source, files, stubs, entry, *, prefix=(), timeout=180, **extra):
    # The space shows whether a case quotes its paths.
    with tempfile.TemporaryDirectory(prefix=case + ' ') as folder:
        work = Path(folder)
        stage(source, work / 'shell', files, stubs, entry)
        result = subprocess.run([*prefix, 'qs', '-p', str(work / 'shell/shell.qml'), '--no-color'], text=True,
                                capture_output=True, timeout=timeout, check=False, env=environment(work, **extra))
        return report(case, result.stdout + result.stderr, result.returncode)


def finish(outcomes):
    raise SystemExit(0 if outcomes and all(outcomes) else 1)
