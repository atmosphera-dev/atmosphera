"""Run FixtureSteps QML fixtures against a private shell copy, VM only."""
import argparse
import json
from pathlib import Path
import re
import shutil

from fixture_profile import without_shell_overrides
from presentation_harness import add_execution_arguments, check_execution_paths, run_harness, write_receipt

FIXTURES = Path(__file__).resolve().parent / 'fixtures'
QML_ERRORS = re.compile(r'Failed to load configuration|TypeError:|ReferenceError:|SyntaxError:|is not a type|Binding loop')


def parse_args(description):
    """Accept a fresh disk-backed workspace and copy the tested source into it."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('--source', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--workspace', type=Path, required=True, help='fresh disk-backed guest directory')
    add_execution_arguments(parser)
    args = parser.parse_args()
    args.source, args.workspace = args.source.resolve(), args.workspace.resolve()
    check_execution_paths(parser, args.workspace, source=args.source)
    args.workspace.mkdir()
    args.shell = args.workspace / 'shell'
    shutil.copytree(args.source, args.shell, ignore=shutil.ignore_patterns('.git', '__pycache__', '*.bak'))
    # The tested source may predate the fixtures.
    place_fixture(args.shell, 'FixtureSteps.qml')
    return args


def place_fixture(shell, name):
    """Put this runner's fixture into the tested copy, so its relative imports are the tested ones."""
    return Path(shutil.copy2(FIXTURES / name, shell / 'Scripts/dev/fixtures' / name))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value) + '\n')


def run_steps(args, name, fixture, settings, env=None, known_errors=()):
    """Return the receipt and log of one fixture run with its own profile.

    known_errors holds text from errors in code the fixture loads but doesn't test. They are only noted.
    """
    work = args.workspace / name
    work.mkdir()
    config = work / 'config'
    write_json(config / 'settings.json', dict(settingsVersion=67))
    for section, values in settings.items():
        write_json(config / 'settings' / (section + '.json'), values)
    shutil.copy2(FIXTURES / fixture, args.shell / 'steps-probe.qml')
    child = dict(without_shell_overrides(), QT_QPA_PLATFORM='wayland', QT_QUICK_BACKEND='software', QT_FORCE_STDERR_LOGGING='1',
                 XDG_CURRENT_DESKTOP='', NIRI_SOCKET='', HYPRLAND_INSTANCE_SIGNATURE='', SWAYSOCK='',
                 LABWC_PID='', DISPLAY='', ATMOSPHERA_CONFIG_DIR=str(config) + '/',
                 ATMOSPHERA_CACHE_DIR=str(work / 'cache') + '/', ATMOSPHERA_STATE_DIR=str(work / 'state') + '/',
                 ATMOSPHERA_SETTINGS_FILE=str(config / 'settings.json'),
                 ATMOSPHERA_UPGRADELOG_URL='http://127.0.0.1:9')
    for key, leaf in (('HOME', 'home'), ('XDG_CONFIG_HOME', 'xdg-config'), ('XDG_DATA_HOME', 'data'),
                      ('XDG_CACHE_HOME', 'cache'), ('XDG_STATE_HOME', 'state')):
        (work / leaf).mkdir(exist_ok=True)
        child[key] = str(work / leaf)
    child.update(env or {})
    execution = run_harness(['dbus-run-session', '--', 'qs', '--no-color', '-n', '-p',
                             str(args.shell / 'steps-probe.qml')], work, child, args.budget)
    log = (work / 'shell.log').read_text(errors='replace')
    steps = [json.loads(line.split('STEP|', 1)[1]) for line in log.splitlines() if 'STEP|' in line]
    errors, known = [], []
    for line in filter(QML_ERRORS.search, log.splitlines()):
        (known if any(text in line for text in known_errors) else errors).append(line)
    receipt = dict(passed=bool(steps) and 'STEPS_DONE|0' in log and all(step['passed'] for step in steps)
                   and not errors, steps=steps, qml_errors=errors,
                   known_errors=known)
    write_receipt(work, receipt, execution)
    for step in steps:
        print(f"{'PASS' if step['passed'] else 'FAIL'} {name}: {step['name']}"
              + ('' if step['passed'] else f" ({step['error']}; {json.dumps(step['detail'])})"))
    for error in known:
        print(f'NOTE {name}: {error}')
    for error in errors:
        print(f'FAIL {name}: {error}')
    if not steps:
        print(f"FAIL {name}: no step ran; see {work / 'shell.log'}")
    return receipt, log


def check(name, passed, detail=''):
    """Report one runner-side observation."""
    print(f"{'PASS' if passed else 'FAIL'} {name}" + ('' if passed else f' ({detail})'))
    return passed
