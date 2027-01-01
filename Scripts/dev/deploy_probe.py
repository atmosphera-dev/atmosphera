"""Keyboard shortcut requests on the real queue and settings store, in scenarios.

Guest-only, in its Wayland session, with TMPDIR on its disk. Only the program that
deploys a style is a stand-in: it waits while a file named "hold" exists, and fails
while there is one named "fail", or "fail-" and the style. fixtures/DeployProbe.qml is the other half.
"""
import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from plugin_core_probe import FIXTURES, put_json, require, run_probe

DEPLOY = '''#!/usr/bin/env bash
echo "start ${*: -1}" >> "$DEPLOY_ROOT/log"
while [[ -e $DEPLOY_ROOT/hold ]]; do sleep .02; done
[[ ! -e $DEPLOY_ROOT/fail && ! -e $DEPLOY_ROOT/fail-${*: -1} ]]; code=$?
echo "end ${*: -1}" >> "$DEPLOY_ROOT/log"
((code)) && echo "[bindings-apply] managed keyd layer is not writable" >&2
exit $code
'''


def exercise(fixture, source, output, work, scenario, style):
    """style: what is stored before, None for a new profile."""
    config, home, root = work / 'config', work / 'home', work / 'root'
    for directory in (config / 'settings', home / 'Pictures/Wallpapers', root):
        directory.mkdir(parents=True)
    if style:
        put_json(config / 'settings.json', {})
        put_json(config / 'settings/bindings.json', {'environment': style})
    deploy = work / 'deploy'
    deploy.write_text(DEPLOY)
    env = {'DEPLOY_ROOT': str(root), 'DEPLOY_SCENARIO': scenario, 'HOME': str(home), 'NIRI_SOCKET': '',
           'XDG_CONFIG_HOME': str(home / '.config'), 'XDG_CACHE_HOME': str(home / '.cache'), 'XDG_DATA_HOME': str(home / '.local/share')}
    # The source under test can be a parent without the fixture's own component.
    code, log = run_probe(source, work, output, fixture, env, {'Scripts/bash/atmosphera': deploy, 'Scripts/dev/fixtures/DeployProbe.qml': FIXTURES / 'DeployProbe.qml'},
                          config=config, limit=90)
    require('DEPLOY_PROBE|' in log, f'no report; see {output}/run.log')
    results = json.loads(log.split('DEPLOY_PROBE|', 1)[1].split('|END', 1)[0])
    results['reached the end'] = code == 0
    return results


def main(description, label, fixture, scenarios, rules, style=None):
    """rules: a TreeTest for the plain functions. style: as in exercise()."""
    parser = argparse.ArgumentParser(description=description, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--scenario', choices=scenarios, action='append')
    args = parser.parse_args()
    if 'TMPDIR' not in os.environ:
        parser.error('set TMPDIR to the disk-backed workspace of the assigned VM')
    source, output = args.source.resolve(), args.output.resolve()
    output.mkdir(parents=True)
    rules.source = source
    outcome = rules().run()
    failed = not outcome.wasSuccessful()
    print('FAIL' if failed else 'PASS', 'rules', *(text for _, text in outcome.failures + outcome.errors), flush=True)
    for scenario in args.scenario or scenarios:
        (output / scenario).mkdir()
        with TemporaryDirectory(prefix='dp-') as work:
            results = exercise(fixture, source, output / scenario, Path(work), scenario, style)
        for name, passed in results.items():
            print('PASS' if passed is True else 'FAIL', f'{scenario}: {name}', '' if passed is True else json.dumps(passed), flush=True)
        failed = failed or any(passed is not True for passed in results.values())
    print(label + ':', 'FAIL' if failed else 'PASS')
    return failed
