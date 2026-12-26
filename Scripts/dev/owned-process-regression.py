#!/usr/bin/env python3
"""Actual native-heap and consumer-pattern regression for OwnedProcess (VM)."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from urllib.parse import quote

from filechooser_isolation import enter, profile_env
from filechooser_profile import current_profile, exact_source, profile_argument
from filechooser_leaks import build_probe, native_query
from owned_process_consumers import CONTRACTS, problems_in


def main():
    enter(runtime_seconds=600)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--label', required=True)
    profile_argument(parser)
    args = parser.parse_args()
    source = args.source.resolve()
    assert exact_source(source)
    runtime, output = current_profile().runtime / args.label, current_profile().evidence / args.label
    runtime.mkdir(); output.mkdir()
    cases, samples, contracts = [], [], set()
    complete, failure = False, ''

    def check(name, condition, detail=None):
        cases.append({'case': name, 'pass': bool(condition), 'detail': detail})
        print(name, 'PASS' if condition else 'FAIL', flush=True)
        assert condition, name

    def contract(name, condition, detail=None):
        """A check that qualifies one of the contracts the catalog names."""
        assert name in CONTRACTS, name
        contracts.add(name)
        check('contract-' + name, condition, detail)

    shell = runtime / 'shell'
    shutil.copytree(source, shell, symlinks=True)
    probe = shell / 'owned-process-test.qml'
    template = (source / 'Scripts/dev/fixtures/OwnedProcessRegression.qml').read_text()
    probe.write_text(template.replace('../../../Helpers/OwnedProcess.js', 'Helpers/OwnedProcess.js'))
    shutil.copy2(probe, output / probe.name)
    shutil.copy2(shell / 'Helpers/OwnedProcess.js', output / 'OwnedProcess.js')
    library = build_probe(source, runtime, output)
    address = Path(os.environ['FILECHOOSER_ISOLATION']) / 'run/native-heap.sock'
    env = dict(profile_env(runtime / 'profile'), MALLOC_CONF='dirty_decay_ms:0,muzzy_decay_ms:0', OWNED_TEST_INHERITED='inherited-value')
    (runtime / 'profile/config/settings.json').write_text((source / 'Configs/defaults.json').read_text())

    def ipc(member, *values, check=True):
        result = subprocess.run(['timeout', '10', 'qs', '-p', str(probe), 'ipc', 'call', 'ownedProcessTest', member, *map(str, values)],
                                env=env, capture_output=True, text=True, timeout=15, check=check)
        if member != 'state':
            (output / ('ipc-' + member + '.json')).write_text(json.dumps({'member': member, 'arguments': list(values),
                'exit': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr}, indent=2))
            assert not result.stdout.strip(), result.stdout
        return result.stdout.strip()

    def encoded(value):
        # qs's typed IPC argument reader reparses quotes inside JSON even when
        # argv is passed without a shell; keep one opaque whitespace-free token.
        return quote(json.dumps(value, ensure_ascii=True), safe='')

    def state():
        value = json.loads(ipc('state'))
        (output / 'last-state.json').write_text(json.dumps(value, indent=2))
        return value

    def wait(fn, seconds=15):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            value = fn()
            if value:
                return value
            time.sleep(.03)
        raise AssertionError('consumer did not observe completion')

    def result(name):
        return wait(lambda: state()['results'].get(name))

    def run(name, argv, data=None):
        ipc('start', encoded({'name': name, 'argv': argv, 'input': data}))
        row = result(name)
        check(name + '-settles-once', row['calls'] == 1, row)
        return row['result']

    with (output / 'subject.log').open('w') as log:
        app = subprocess.Popen(['timeout', '520', sys.executable, '-B', str(source / 'Scripts/dev/filechooser-no-thp.py'),
                                'env', 'LD_PRELOAD=' + str(library), 'FILECHOOSER_NATIVE_SOCKET=' + str(address),
                                'qs', '-p', str(probe)], cwd=shell, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            end = time.monotonic() + 30
            while True:
                value = ipc('state', check=False)
                if address.exists() and value.startswith('{'):
                    break
                assert app.poll() is None and time.monotonic() < end, 'cold start'
                time.sleep(.1)
            pid = state()['pid']
            check('native-observer-is-actual-subject', native_query(address)['pid'] == pid)
            check('subject-thp-off', 'THP_enabled:\t0' in Path(f'/proc/{pid}/status').read_text())
            problems = problems_in(source)
            check('all-production-consumers-covered', not problems, problems)
            # Compact: qs 0.3.2 never answers an IPC call with an argument of some 20 KB, encoded.
            payload = json.dumps({'value': 'résumé 日本語 #?%', 'items': list(range(2000))}, ensure_ascii=False, separators=(',', ':'))
            script = 'import json,sys; data=json.load(sys.stdin); print(json.dumps({"ok":True,"state":data},ensure_ascii=False)); print("diagnostic",file=sys.stderr)'
            row = run('json-input', ['python3', '-c', script], payload)
            contract('json-input', row['success'] and row['exitCode'] == row['exitStatus'] == 0
                     and json.loads(row['stdout']) == {'ok': True, 'state': json.loads(payload)} and row['stderr'] == 'diagnostic\n')
            row = run('arguments', ['python3', '-c', 'import json,sys; print(json.dumps({"ok":True,"argument":sys.argv[1]},ensure_ascii=False))', 'spaces 日本語 #?%'])
            contract('arguments', row['success'] and json.loads(row['stdout']) == {'ok': True, 'argument': 'spaces 日本語 #?%'})
            row = run('environment', ['env', 'OWNED_OVERRIDE=override', 'python3', '-c',
                                      'import json,os; print(json.dumps([os.environ["OWNED_TEST_INHERITED"],os.environ["OWNED_OVERRIDE"],os.getcwd()]))'])
            contract('environment', row['success'] and json.loads(row['stdout']) == ['inherited-value', 'override', str(shell)])
            folder = runtime / 'directory with spaces'; folder.mkdir()
            row = run('working-directory', ['sh', '-c', 'cd "$1" && pwd', 'sh', str(folder)])
            check('explicit-child-working-directory', row['success'] and row['stdout'].strip() == str(folder))
            ipc('chain', encoded(['sh', '-c', 'printf stage']))
            contract('sequence', result('chain-first')['calls'] == result('chain-second')['calls'] == 1)
            row = run('nonzero', ['sh', '-c', 'printf output; printf error >&2; exit 7'])
            contract('exit-status', not row['success'] and row['stdout'] == 'output' and row['stderr'] == 'error'
                  and row['exitCode'] == 7 and row['exitStatus'] == 0)
            row = run('empty-command', [])
            check('empty-command-failure', not row['success'] and row['exitCode'] is None and row['error'] == 'Empty child command')
            row = run('missing-command', ['/nonexistent/owned-process-regression'])
            check('failed-start-settles', not row['success'] and row['error'])
            row = run('timeout', ['timeout', '.2', 'sleep', '10'])
            check('caller-timeout-exit-code', not row['success'] and row['exitCode'] == 124 and row['exitStatus'] == 0)
            ipc('status', encoded(['sh', '-c', 'printf output; printf error >&2; exit 3']))
            row = result('status')
            contract('status-only', row['calls'] == 1 and not row['result']['success'] and row['result']['exitCode'] == 3
                     and row['result']['stdout'] == row['result']['stderr'] == '')
            ipc('built', 'built', encoded(['sh', '-c', 'printf built']))
            row = result('built')
            contract('built', row['calls'] == 1 and row['result']['success'] and row['result']['stdout'] == 'built')
            ipc('built', 'built-nothing', encoded(None))
            check('nothing-built-settles', result('built-nothing')['calls'] == 1 and not result('built-nothing')['result']['success'])
            worker = 'import sys\nfor line in sys.stdin:\n print("reply:"+line.strip(),flush=True)\nprint("EOF",flush=True)\nsys.exit(int(sys.argv[1]))'
            for name, code, error in (('stream', '0', ''), ('stream-failed', '4', 'Worker failed (exit 4, status 0)')):
                ipc('stream', name, encoded(['python3', '-u', '-c', worker, code]))
                wait(lambda: state()['childPid'])
                ipc('write', encoded('first\n'))
                wait(lambda: state()['streamed'] == ['reply:first'])
                ipc('write', encoded('second\n'))
                wait(lambda: state()['streamed'] == ['reply:first', 'reply:second'])
                check(name + '-lines-arrive-before-its-end', name not in state()['results'])
                ipc('closeInput')
                row = result(name)
                settled = row == {'calls': 1, 'result': {'error': error, 'lines': ['reply:first', 'reply:second', 'EOF']}}
                if name == 'stream':
                    contract('stream', settled, row)
                else:
                    check(name + '-end', settled, row)
            ipc('stream', 'stream-missing', encoded(['/nonexistent/owned-process-regression']))
            row = result('stream-missing')
            check('stream-failed-start-settles', row == {'calls': 1, 'result': {'error': 'Worker failed to start', 'lines': []}}, row)
            ipc('streamChain', encoded(['sh', '-c', 'echo stage']))
            check('stream-reentrant-completion', result('stream-first') == result('stream-second')
                  == {'calls': 1, 'result': {'error': '', 'lines': ['stage']}})
            ipc('ownedStream', encoded(['sh', '-c', 'echo up; exec sleep 30']))
            child = wait(lambda: state()['streamed'] == ['up'] and state()['childPid'])
            ipc('destroyOwner')
            wait(lambda: not Path(f'/proc/{child}').exists())
            check('stream-owner-teardown-reaps-child-without-completion', 'stream-owner' not in state()['results'])
            for name, action in (('cancel', 'stop'), ('kill', 'kill')):
                ipc('start', encoded({'name': name, 'argv': ['sleep', '30'], 'input': None}))
                child = wait(lambda: state()['childPid'])
                ipc(action)
                row = result(name)
                stopped = row['calls'] == 1 and not row['result']['success']
                if name == 'cancel':
                    contract('cancel', stopped, row)
                else:
                    check(name + '-native-process-control', stopped, row)
                wait(lambda: not Path(f'/proc/{child}').exists())
            ipc('owned', encoded(['sleep', '30']))
            child = wait(lambda: state()['childPid'])
            ipc('destroyOwner')
            wait(lambda: not Path(f'/proc/{child}').exists())
            check('owner-teardown-reaps-child-without-completion', 'owner' not in state()['results'])
            # Warm200, then measure1000 fresh real children after explicit GC.
            # Old inline compilation retained ~7KiB/child in the causal probe;
            # the1MiB bound admits startup/cache jitter, not that linear growth.
            def batch(count):
                before = state()['completed']
                ipc('batch', count)
                wait(lambda: state()['completed'] == before + count and state()['pending'] == 0, 45)
                assert state()['failures'] == 0
                time.sleep(.3)
                ipc('collect')
                stats = native_query(address)
                assert stats['pid'] == pid
                samples.append({'children': before + count, 'native': stats})
                (output / 'native-samples.json').write_text(json.dumps(samples, indent=2))
            batch(200)
            for _ in range(5):
                batch(200)
            growth = samples[-1]['native']['allocated_bytes'] - samples[0]['native']['allocated_bytes']
            check('1000-children-native-retention-bounded', growth < 1024 * 1024,
                  {'measured_children': 1000, 'warmup_children': 200, 'growth_bytes': growth, 'limit_bytes': 1024 * 1024})
            # The private-bus one needs a counterpart: owned-process-contract-regression.py.
            check('every-contract-ran', contracts == set(CONTRACTS) - {'bus-lease'}, sorted(contracts))
            ipc('quit'); app.wait(timeout=15)
            check('cold-subject-exit', app.returncode == 0)
            complete = True
        except Exception as error:
            failure = repr(error)
            (output / 'failure-state.json').write_text(json.dumps(state(), indent=2))
            raise
        finally:
            if app.poll() is None:
                ipc('quit'); app.wait(timeout=15)
            (output / 'result.json').write_text(json.dumps({'passed': complete and all(c['pass'] for c in cases),
                'complete': complete, 'failure': failure, 'cases': cases, 'native_samples': samples}, indent=2))


if __name__ == '__main__':
    main()
