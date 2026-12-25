#!/usr/bin/env python3
"""Serial/parallel equivalence, progress as it happens and pool lifetime controls."""
import errno
import importlib.util
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT/'Scripts/dev/check-settings-writes.py'


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run(root, report, extra=(), cpu_count=None):
    argv = [str(SCRIPT), '--root', str(root), '--report', str(report), '--check', *extra]
    if cpu_count is None:
        command = [sys.executable, '-B', *argv]
    else:
        code = ('import os,runpy,sys; os.cpu_count=lambda: ' + cpu_count
                + '; sys.argv=' + repr(argv) + '; runpy.run_path(sys.argv[0],run_name="__main__")')
        command = [sys.executable, '-B', '-c', code]
    return subprocess.run(command, capture_output=True, timeout=60)


def read_records(stderr):
    prefix = 'SETTINGS_WRITES_TIME: '
    return [json.loads(line.removeprefix(prefix)) for line in stderr.decode().splitlines() if line.startswith(prefix)]


def require_settled(records, paths):
    """Each file is started once, then finished once; the counts follow the records."""
    require(len(records) == 2*len(paths), 'timing records lost a file')
    for path in paths:
        require([r['status'] for r in records if r['file'] == path] == ['started', 'finished'],
                path+' was not started once and then finished once')
    completed = 0
    for record in records:
        completed += record['status'] == 'finished'
        require(record['filesCompleted'] == completed and record['filesTotal'] == len(paths)
                and record['totalSeconds'] >= 0 and record.get('seconds', 0) >= 0, 'invalid worker timing/progress')


def starts_are_reported_while_a_file_is_held(root):
    """The first file blocks while it is read; the second one's progress must still arrive."""
    held, other = root/'held/0.qml', root/'held/1.qml'
    held.parent.mkdir()
    os.mkfifo(held)
    other.write_text('import QtQml\nQtObject {}\n')
    command = [sys.executable, '-B', str(SCRIPT), '--root', str(root), '--check', '--workers', '2', '--timings', 'held']
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    received = b''
    try:
        def seen():
            return {(r['file'], r['status']) for r in read_records(received[:received.rfind(b'\n')+1])}

        while not seen() >= {('held/0.qml', 'started'), ('held/1.qml', 'finished')}:
            # Only a guard against waiting forever; the first file can't settle by itself.
            require(bool(select.select([process.stderr], [], [], 60)[0]), 'a held file hid the progress of the others')
            part = os.read(process.stderr.fileno(), 65536)
            require(bool(part), 'the checker stopped before the held file was supplied')
            received += part
        require(('held/0.qml', 'finished') not in seen(), 'a file was finished before it was read')
        held.write_text('import QtQml\nQtObject {}\n')
        output, rest = process.communicate(timeout=60)
    except BaseException:
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        raise
    finally:
        held.unlink()
        other.unlink()
        held.parent.rmdir()
    require(process.returncode == 0 and b'SETTINGS_WRITES: PASS (2 files' in output, 'the held run did not pass')
    require_settled(read_records(received+rest), ['held/0.qml', 'held/1.qml'])


def exits(pid, seconds):
    """Whether a process is gone, or goes within the wait.

    SIGKILL is asynchronous for a grandchild, so wait for its exit notification instead
    of sampling /proc. A reaped group leader's number stays in use while its group has
    another member; pidfd_open then fails with EINVAL, not with ESRCH.
    """
    try:
        descriptor = os.pidfd_open(pid)
    except OSError as error:
        if error.errno in (errno.ESRCH, errno.EINVAL):
            return True
        raise
    try:
        return bool(select.select([descriptor], [], [], seconds)[0])
    finally:
        os.close(descriptor)


def a_reaped_leader_counts_as_gone_and_its_child_does_not():
    code = ('import os,signal\nchild=os.fork()\nif child: print(child,flush=True); os._exit(0)\n'
            'os.close(1)\nwhile True: signal.pause()\n')
    leader = subprocess.Popen([sys.executable, '-B', '-c', code], stdout=subprocess.PIPE, start_new_session=True)
    try:
        child = int(leader.communicate(timeout=60)[0])
        require(exits(leader.pid, 0), 'a reaped group leader was taken for a running process')
        require(not exits(child, 0), 'a running process was taken for a finished one')
    finally:
        os.killpg(leader.pid, signal.SIGKILL)
    require(exits(child, 10), 'a killed process was not seen to exit')


def main():
    with tempfile.TemporaryDirectory(prefix='settings-parallel-') as temporary:
        root = Path(temporary)
        (root/'Configs').mkdir()
        (root/'Configs/settings-schema.json').write_bytes((ROOT/'Configs/settings-schema.json').read_bytes())
        cases = json.loads((ROOT/'Scripts/dev/fixtures/settings-writes/cases.json').read_text())
        for index, case in enumerate(cases):
            suffix = '.js' if 'js' in case else '.qml'
            (root/(f'{index:03d}-case'+suffix)).write_text(case.get('qml', case.get('js')))
        for directory in ('.git', 'node_modules', 'Scripts/dev/fixtures/settings-writes'):
            hidden = root/directory/'excluded.qml'
            hidden.parent.mkdir(parents=True)
            hidden.write_text('not valid QML')
        serial_report = root/'serial.json'
        serial = run(root, serial_report, ['--workers', '1'])
        require(serial.returncode == 1 and b'SETTINGS_WRITES: FAIL' in serial.stdout,
                'fixture errors must remain rejected in serial mode')
        expected = serial_report.read_bytes()
        require(json.loads(expected)['files'] == len(cases), 'input exclusions or file count changed')
        for label, workers, cpu in (('two', ['--workers', '2'], None),
                                    ('four', ['--workers', '4'], None),
                                    ('automatic', [], '2'), ('unknown-cpus', [], 'None')):
            report = root/(label+'.json')
            result = run(root, report, workers, cpu)
            require((result.returncode, result.stdout, result.stderr)
                    == (serial.returncode, serial.stdout, serial.stderr), label+' CLI bytes/status differ')
            require(report.read_bytes() == expected, label+' report bytes differ')
        timed_report = root/'timed.json'
        timed = run(root, timed_report, ['--workers', '2', '--timings'])
        require(timed.returncode == serial.returncode and timed.stdout == serial.stdout
                and timed_report.read_bytes() == expected, 'timing mode changes analysis')
        paths = sorted(p.name for p in root.iterdir() if p.suffix in ('.qml', '.js'))
        require_settled(read_records(timed.stderr), paths)
        one = run(root, root/'timed-one.json', ['--workers', '2', '--timings', paths[0]])
        require_settled(read_records(one.stderr), paths[:1])
        empty = run(root, root/'timed-empty.json', ['--workers', '2', '--timings', 'Configs'])
        require(empty.returncode == 0 and empty.stderr == b'', 'empty input reported progress')
        starts_are_reported_while_a_file_is_held(root)
        for workers in ('0', '-1', 'invalid'):
            result = run(root, root/'invalid.json', ['--workers', workers])
            require(result.returncode == 2 and b'--workers' in result.stderr, 'invalid override accepted')
        # One-file and empty roots bypass the pool without changing the report.
        for label, paths in (('one', ['000-case.qml']), ('empty', ['Configs'])):
            a = root/(label+'-serial.json'); b = root/(label+'-parallel.json')
            first = run(root, a, ['--workers', '1', *paths])
            second = run(root, b, ['--workers', '2', *paths])
            require((first.returncode, first.stdout, first.stderr, a.read_bytes())
                    == (second.returncode, second.stdout, second.stderr, b.read_bytes()), label+' differs')
        broken = root/'unreadable.qml'
        broken.write_bytes(b'\xff')
        failure_report = root/'failed.json'
        failed = run(root, failure_report, ['--workers', '2'])
        require(failed.returncode != 0 and b'UnicodeDecodeError' in failed.stderr
                and b'SETTINGS_WRITES: PASS' not in failed.stdout and not failure_report.exists(),
                'worker failure was hidden or published a successful report')
        for workers in ('1', '2'):
            failed = run(root, failure_report, ['--workers', workers, '--timings'])
            records = read_records(failed.stderr)
            require(failed.returncode != 0 and b'SETTINGS_WRITES: PASS' not in failed.stdout,
                    'timing mode hid a worker failure')
            require([r['status'] for r in records if r['file'] == broken.name] == ['started', 'failed'],
                    'a failed file must be started and then failed, never finished')
            require(records[-1]['filesCompleted'] == sum(r['status'] == 'finished' for r in records),
                    'a failed file was counted as completed')

        spec = importlib.util.spec_from_file_location('settings_contract_runner', ROOT/'Scripts/dev/settings-contract-check.py')
        runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(runner)
        sleeper = root/'pool-lifetime.py'
        receipt = root/'pool-pids.json'
        sleeper.write_text('import json,os,signal,sys\nfrom pathlib import Path\n'
                           'child=os.fork()\n'
                           'if child: Path(sys.argv[1]).write_text(json.dumps([os.getpid(),child,os.getpgrp()]))\n'
                           'while True: signal.pause()\n')
        try:
            runner.run_command([sys.executable, '-B', str(sleeper), str(receipt)], root, 1)
        except subprocess.TimeoutExpired:
            pass
        else:
            raise RuntimeError('whole-command deadline was not enforced')
        parent, child, group = json.loads(receipt.read_text())
        require(group == parent and group != os.getpgrp(), 'command did not own a private process group')
        for pid in (parent, child):
            require(exits(pid, 10), 'timeout left a parent or worker running')
        a_reaped_leader_counts_as_gone_and_its_child_does_not()
    print(f'SETTINGS_WRITES_PARALLEL_SELFTEST: PASS ({len(cases)} cases, workers 1/2/4/auto, ordered bytes, failures, group timeout)')


if __name__ == '__main__':
    main()
