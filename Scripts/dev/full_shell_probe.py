"""Run ordered probe steps inside a disposable copy of the complete shell.

Callers supply QML step functions. Each runs repeatedly until it returns true,
so steps wait for the state they need instead of for elapsed time. A step
reports outcomes with probeCheck(name, passed, detail). Guest only.
"""
import json
import os
from pathlib import Path
import re
import shutil

from presentation_harness import add_execution_arguments, check_execution_paths, run_harness, write_receipt
from qml_probe import inject_probe, probe_owner_path

DRIVER = r'''
  property int probeStep: 0
  property bool probeReady: false
  property bool probeStarted: false

  function probeCheck(name, passed, detail) {
    console.log("SHELL_PROBE_CASE " + JSON.stringify({name: name, passed: !!passed, detail: detail ?? null}));
  }

  // The session starts this timer once settings are loaded.
  Connections {
    target: delayedInitTimer
    function onTriggered() { shellRoot.probeReady = true; }
  }

  Timer {
    interval: 25
    running: true
    repeat: true
    onTriggered: {
      // Let the fresh profile finish requesting its own first-run panel.
      if (!Quickshell.screens[0] || !shellRoot.probeReady || wizardRetryTimer.running)
        return;
      if (!shellRoot.probeStarted) {
        shellRoot.probeStarted = true;
        console.log("SHELL_PROBE_START");
      }
      try {
        if (!shellRoot.probeSteps[shellRoot.probeStep]())
          return;
      } catch (error) {
        shellRoot.probeCheck("step-" + shellRoot.probeStep, false, String(error));
      }
      if (++shellRoot.probeStep === shellRoot.probeSteps.length) {
        stop();
        console.log("SHELL_PROBE_DONE");
        Qt.quit();
      }
    }
  }
'''
QML_ERRORS = r'Failed to load configuration|TypeError:|ReferenceError:|SyntaxError:|is not a type|is unavailable'


def record_calls(source, names, *, root_id='root'):
    """Make named no-argument functions inert; each reports to probeRecorder."""
    for name in names:
        source, count = re.subn(rf'(\n\s*function {name}\(\) \{{)',
                                rf'\1\n    probeRecorder("{name}");\n    return;', source)
        if count != 1:
            raise ValueError(f'expected one function {name}(); found {count}')
    return inject_probe(source, '  property var probeRecorder: name => {}', root_id=root_id)


def probe_arguments(description):
    """Parse and validate the arguments shared by full-shell probes."""
    import argparse
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('--source', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--workspace', type=Path, required=True)
    add_execution_arguments(parser)
    args = parser.parse_args()
    args.workspace = args.workspace.resolve()
    check_execution_paths(parser, args.workspace, source=args.source)
    return args


def run_probe(args, steps, expected, *, members='', imports='', edit=None):
    """Return 0 when every expected case passed and no QML error was logged while the steps ran."""
    work = args.workspace
    work.mkdir()
    shell = work / 'shell'
    shutil.copytree(args.source, shell, ignore=shutil.ignore_patterns('.git', '.envrc', '__pycache__', '*.bak'))
    if edit:
        edit(shell)
    entry = probe_owner_path(shell)
    probe = f'{DRIVER}\n{members}\n  readonly property var probeSteps: [\n{steps}\n  ]\n'
    entry.write_text(inject_probe(imports + entry.read_text(), probe))
    env = dict(os.environ, QT_QPA_PLATFORM='wayland', QT_QUICK_BACKEND='software')
    for key, leaf in (('HOME', 'home'), ('XDG_CONFIG_HOME', 'config'), ('XDG_DATA_HOME', 'data'),
                      ('XDG_CACHE_HOME', 'cache'), ('XDG_STATE_HOME', 'state')):
        (work / leaf).mkdir()
        env[key] = str(work / leaf)
    env['ATMOSPHERA_CONFIG_DIR'] = str(work / 'config/atmosphera') + '/'
    execution = run_harness(['dbus-run-session', '--', 'qs', '-p', str(shell), '--no-color'], work, env, args.budget)
    text = (work / 'shell.log').read_text(errors='replace')
    cases = [json.loads(line.split('SHELL_PROBE_CASE ', 1)[1]) for line in text.splitlines()
             if 'SHELL_PROBE_CASE ' in line]
    # Startup belongs to the cold-load check; this one covers the steps.
    errors = [line for line in text.partition('SHELL_PROBE_START')[2].splitlines() if re.search(QML_ERRORS, line)]
    names = [case['name'] for case in cases]
    receipt = dict(passed=names == expected and all(case['passed'] for case in cases)
                   and 'SHELL_PROBE_DONE' in text and not errors,
                   cases=cases, missing=[name for name in expected if name not in names], qml_errors=errors)
    write_receipt(work, receipt, execution)
    for case in cases:
        print(f"{'PASS' if case['passed'] else 'FAIL'} {case['name']}"
              + ('' if case['passed'] else f" {json.dumps(case['detail'])}"))
    print(json.dumps(dict(passed=receipt['passed'], missing=receipt['missing'], qml_errors=errors)))
    return 0 if receipt['passed'] else 1
