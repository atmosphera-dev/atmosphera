#!/usr/bin/env python3
"""A runner passes only if its children, its clean-up and all of its cases did; guest only.

Usage: TMPDIR=/guest/disk python Scripts/dev/fixture-verdict-selftest.py
Children are real processes. Where a runner itself is tested, its compositor and shell are stand-ins.
"""
import ast
from contextlib import contextmanager
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from fixture_profile import without_shell_overrides  # noqa: E402
from fixture_receipts import case_verdict, receipt_run, receipt_scope, stage_progress, stage_receipt  # noqa: E402
from fixture_resources import (  # noqa: E402
    FixtureResources, OwnedChild, end_process_group, group_members, require_success, run_probe, settle_child,
    stop_service, stopped_shell_failure)

RUNNERS = {
    'launcher-guard-pointer': 'result.json', 'launcher-paste-handoff': 'result.json',
    'launcher-paste-retention': 'result.json', 'launcher-paste-regression': 'result.json',
    'launcher-paste-deadline': 'result.json', 'compositor-focus-identity': 'result.json',
    'launcher-key-owner-e2e': 'result.json', 'launcher-provider-data-e2e': 'result.json',
    'launcher-binding-regression': 'result.json', 'launcher-category-regression': 'result.json',
    'filechooser-scroll-regression': 'scroll-result.json', 'filechooser-process-io-regression': 'result.json',
    'filechooser-isolation-regression': 'result.json', 'settings-retained-preview-regression': 'result.json',
    'settings-record-list-owner-regression': 'result.json', 'settings-profile-runtime-regression': 'result.json',
}


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), HERE / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def child(code=0, *, waits_for=None, ignores_term=False, term_status=None):
    """A process that leads its own group and ends with code, once the file it waits for exists."""
    on_term = 'signal.SIG_IGN' if ignores_term else f'lambda *_: sys.exit({term_status})'
    script = ('import pathlib, signal, sys, time\n'
              + (f'signal.signal(signal.SIGTERM, {on_term})\n' if ignores_term or term_status is not None else '')
              + 'print("ready", flush=True)\n'
              + (f'while not pathlib.Path({str(waits_for)!r}).exists(): time.sleep(.01)\n' if waits_for else '')
              + f'sys.exit({code})\n')
    process = subprocess.Popen([sys.executable, '-u', '-c', script], stdout=subprocess.PIPE, text=True,
                               start_new_session=True)
    process.stdout.readline()
    process.stdout.close()
    return process


class WorkTest(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])))
        self.leave = self.work / 'leave'

    def receipt(self, path='result.json'):
        return json.loads((self.work / path).read_text())


class ChildTests(WorkTest):
    def test_success_is_status_zero_in_time(self):
        require_success('child', 0)
        for status, timed_out in ((23, False), (-15, False), (None, False), (0, True)):
            with self.subTest(status=status, timed_out=timed_out), self.assertRaisesRegex(RuntimeError, 'child'):
                require_success('child', status, timed_out=timed_out)

    def test_child_that_leaves_when_asked(self):
        settle_child('child', child(waits_for=self.leave), request=self.leave.touch)

    def test_child_that_ends_by_itself(self):
        settle_child('child', child())
        with self.assertRaisesRegex(RuntimeError, 'exit status 23'):
            settle_child('child', child(23))

    def test_failing_child(self):
        with self.assertRaisesRegex(RuntimeError, 'exit status 23'):
            settle_child('child', child(23, waits_for=self.leave), request=self.leave.touch)

    def test_child_gone_before_it_was_asked(self):
        process = child()
        process.wait(timeout=30)
        with self.assertRaisesRegex(RuntimeError, 'before it was asked'):
            settle_child('child', process, request=lambda: self.fail('asked a child that had ended'))

    def test_child_that_does_not_leave_is_stopped(self):
        process = child(waits_for=self.leave)
        with self.assertRaisesRegex(RuntimeError, 'did not end in time'):
            settle_child('child', process, request=lambda: None, timeout=.2)
        self.assertIsNotNone(process.poll())

    def test_failed_request_is_kept_beside_the_status(self):
        process = child(23, waits_for=self.leave)

        def request():
            self.leave.touch()
            raise OSError('no connection')

        with self.assertRaises(ExceptionGroup) as raised:
            settle_child('child', process, request=request)
        self.assertEqual([type(error) for error in raised.exception.exceptions], [OSError, RuntimeError])

    def test_service(self):
        stop_service('service', child(waits_for=self.leave))
        process = child(waits_for=self.leave, ignores_term=True)
        with self.assertRaisesRegex(RuntimeError, 'did not stop'):
            stop_service('service', process, timeout=.5)
        self.assertIsNotNone(process.poll())

    def test_shell_ended_by_its_owner(self):
        for status in (None, 0, 143):
            with self.subTest(status=status):
                end_process_group('shell', child(waits_for=self.leave, term_status=status))
        with self.assertRaisesRegex(RuntimeError, 'exit status 139'):
            end_process_group('shell', child(waits_for=self.leave, term_status=139))
        process = child(waits_for=self.leave, ignores_term=True)
        with self.assertRaisesRegex(RuntimeError, 'did not stop'):
            end_process_group('shell', process, timeout=.5)
        self.assertIsNotNone(process.poll())
        for status in (0, 23):
            process = child(status)
            process.wait(timeout=30)
            with self.subTest(gone=status), self.assertRaisesRegex(RuntimeError, 'ended on its own'):
                end_process_group('shell', process)

    def test_nothing_of_a_stopped_shell_is_left(self):
        # The first process ends at once; the shell behind it needs a moment longer, or refuses to end.
        shell = ('import pathlib, signal, sys, time\n'
                 'def leave(*_):\n    time.sleep(1); sys.exit(0)\n'
                 'signal.signal(signal.SIGTERM, signal.SIG_IGN if sys.argv[2] == "refuses" else leave)\n'
                 'pathlib.Path(sys.argv[1]).touch()\ntime.sleep(600)')
        wrapper = 'import subprocess, sys, time; subprocess.Popen([sys.executable, "-c", *sys.argv[1:]]); time.sleep(600)'
        for manner, timeout, failure in (('leaves', 30, None), ('refuses', 2, 'did not stop')):
            ready = self.work / manner
            process = subprocess.Popen([sys.executable, '-c', wrapper, shell, str(ready), manner], start_new_session=True)
            while not ready.exists():
                self.assertIsNone(process.poll())
            self.assertEqual(len(group_members(process.pid)), 2)
            with self.subTest(manner=manner):
                if failure:
                    with self.assertRaisesRegex(RuntimeError, failure):
                        end_process_group('shell', process, timeout=timeout)
                else:
                    end_process_group('shell', process, timeout=timeout)
                self.assertEqual(group_members(process.pid), [])

    def test_shell_whose_first_thread_has_ended_still_runs(self):
        script = ('import ctypes, pathlib, threading, time\n'
                  f'def work():\n    while not pathlib.Path({str(self.leave)!r}).exists(): time.sleep(.01)\n'
                  'threading.Thread(target=work).start()\nctypes.CDLL(None).pthread_exit(None)')
        process = subprocess.Popen([sys.executable, '-c', script], start_new_session=True)
        state = Path(f'/proc/{process.pid}/stat')
        while state.read_text().rsplit(')', 1)[1].split()[0] != 'Z':
            pass
        self.assertEqual(group_members(process.pid), [process.pid])
        self.leave.touch()
        process.wait(timeout=30)
        self.assertEqual(group_members(process.pid), [])

    def test_status_of_a_stopped_shell(self):
        for status in (0, -15, 143):
            self.assertIsNone(stopped_shell_failure('shell', status))
        for status in (1, -9, -11, 124, 137, None):
            self.assertIn(str(status), stopped_shell_failure('shell', status))

    def test_probe_log_is_kept_whatever_happens(self):
        for body, timeout, expected in (('', 30, None), ('sys.exit(23)', 30, 'exit status 23'),
                                        ('time.sleep(600)', 5, 'did not end in time')):
            with self.subTest(body=body):
                script = f'import sys, time; print("seen", flush=True); {body}'
                log, failure = run_probe('probe', [sys.executable, '-c', script], self.work / 'run.log',
                                         env=without_shell_overrides(), timeout=timeout)
                self.assertEqual((log, (self.work / 'run.log').read_text()), ('seen\n', 'seen\n'))
                self.assertIn(expected, failure) if expected else self.assertIsNone(failure)

    def test_probe_that_does_not_end_leaves_nothing_behind(self):
        script = ('import subprocess, sys, time\n'
                  'shell = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])\n'
                  'print(shell.pid, flush=True); time.sleep(600)')
        log, failure = run_probe('probe', [sys.executable, '-c', script], self.work / 'run.log',
                                 env=without_shell_overrides(), timeout=5)
        self.assertIn('did not end in time', failure)
        shell = Path(f'/proc/{int(log)}/stat')
        self.assertTrue(not shell.exists() or shell.read_text().rsplit(')', 1)[1].split()[0] == 'Z', 'the shell still runs')

    def test_owned_child_is_settled_once(self):
        for during in (True, False):
            with self.subTest(during=during):
                self.leave.unlink(missing_ok=True)
                asked = []
                with FixtureResources() as resources:
                    owned = OwnedChild(resources, 'child', child(waits_for=self.leave),
                                       request=lambda: (asked.append(True), self.leave.touch()))
                    if during:
                        owned.quit()
                self.assertEqual(asked, [True])


class CaseTests(unittest.TestCase):
    def test_every_expected_case_has_to_run_and_pass(self):
        def judge(*cases):
            result = case_verdict([dict(name=name, passed=passed) for name, passed in cases], ('a', 'b'))
            return result['passed'], result['complete'], result['missing']

        self.assertEqual(judge(('a', True), ('b', True)), (True, True, []))
        self.assertEqual(judge(('a', True), ('b', False)), (False, True, []))
        self.assertEqual(judge(('a', True)), (False, False, ['b']))
        self.assertEqual(judge(), (False, False, ['a', 'b']))
        self.assertEqual(judge(('a', True), ('a', True)), (False, False, ['b']))
        self.assertEqual(judge(('a', True), ('b', True), ('c', True)), (False, False, []))
        self.assertFalse(case_verdict([], ())['passed'])


class RunTests(WorkTest):
    """One small runner, ended the way the real ones are."""
    def run_with(self, *, status=0, timeout=30, answers=True, cleanup=None, cases=('a', 'b')):
        steps = []

        @receipt_run
        def main():
            result, seen = self.work / 'result.json', []
            stage_progress(result, seen)
            with FixtureResources() as resources:
                resources.defer(lambda: steps.append(('last step', result.exists())))
                if cleanup:
                    resources.defer(cleanup)
                process = child(status, waits_for=self.leave)
                resources.defer(settle_child, 'child', process, timeout=timeout,
                                request=self.leave.touch if answers else lambda: None)
                for name in cases:
                    seen.append(dict(name=name, passed=True))
                    stage_progress(result, seen)
                verdict = case_verdict(seen, ('a', 'b'))
                stage_receipt(result, verdict)
            return 0 if verdict['passed'] else 1

        try:
            outcome = main()
        except Exception as error:
            outcome = error
        # The clean-up ran to its end, and nothing had been published by then.
        self.assertEqual(steps, [('last step', False)])
        return outcome, self.receipt()

    def test_all_well(self):
        outcome, receipt = self.run_with()
        self.assertEqual((outcome, receipt['passed'], receipt['complete']), (0, True, True))

    def assert_red(self, outcome, receipt, text):
        self.assertIsInstance(outcome, Exception)
        self.assertEqual((receipt['passed'], receipt['complete'], receipt['status']), (False, False, 'FAIL'))
        self.assertIn(text, receipt['receiptFailure'])
        self.assertEqual([case['name'] for case in receipt['cases']], ['a', 'b'])

    def test_failing_child(self):
        self.assert_red(*self.run_with(status=23), 'exit status 23')

    def test_timeout(self):
        self.assert_red(*self.run_with(answers=False, timeout=.2), 'did not end in time')

    def test_cleanup_error(self):
        def broken():
            raise OSError('settings not restored')

        self.assert_red(*self.run_with(cleanup=broken), 'settings not restored')

    def test_case_that_never_ran(self):
        outcome, receipt = self.run_with(cases=('a',))
        self.assertEqual((outcome, receipt['passed'], receipt['complete'], receipt['missing']), (1, False, False, ['b']))

    def test_failure_before_the_verdict_keeps_what_was_seen(self):
        with self.assertRaises(KeyError), receipt_scope():
            stage_progress(self.work / 'result.json', [dict(name='a', passed=True)])
            raise KeyError('body')
        self.assertEqual((self.receipt()['passed'], len(self.receipt()['cases'])), (False, 1))

    def test_nested_run_waits_for_the_outer_one(self):
        @receipt_run
        def inner():
            stage_receipt(self.work / 'inner.json', dict(status='PASS', passed=True))

        with self.assertRaises(OSError), receipt_scope():
            inner()
            self.assertFalse((self.work / 'inner.json').exists())
            raise OSError('outer clean-up')
        self.assertEqual((self.receipt('inner.json')['status'], self.receipt('inner.json')['passed']), ('FAIL', False))


class GuardShell:
    """What launcher-guard-pointer.py sees of its shell when every control works."""
    def __init__(self, leave):
        self.leave, self.at = leave, None
        self.values = dict(active=True, surfaceEnabled=True, comboEnabled=True, spinEditorEnabled=True, gridEnabled=True,
                           buttonEnabled=True, comboOpacity=1, contentY=0, clicks=0, spin=5, popupVisible=False,
                           selection='a', callerEnabled=True)
        for x, name in enumerate(('grid', 'button', 'spinPlus', 'combo', 'second')):
            self.values[name] = dict(x=x, y=0)

    def command(self, argv, check=True):
        argv = list(map(str, argv))
        answer = ''
        if argv[0] == 'qs':
            member = argv[argv.index('guardPointer') + 1:] if 'guardPointer' in argv else ['show']
            if member[0] == 'show':
                answer = 'target guardPointer'
            elif member[0] == 'state':
                answer = json.dumps(self.values)
            elif member[0] == 'deactivate':
                self.values['active'] = member[1] != 'true'
            elif member[0] == 'caller':
                self.values['callerEnabled'] = member[1] == 'true'
            elif member[0] == 'exitControl':
                self.leave.touch()
        elif '--wheel' in argv:
            self.values['contentY'] += 30
        elif 'mousemove' in argv:
            self.at = int(argv[argv.index('-x') + 1])
        elif 'click' in argv:
            name = ('grid', 'button', 'spinPlus', 'combo', 'second')[self.at]
            self.values.update({'button': dict(clicks=1), 'spinPlus': dict(spin=6), 'combo': dict(popupVisible=True),
                                'second': dict(selection='b')}[name])
        return SimpleNamespace(stdout=answer, returncode=0)

    def wait(self, predicate, seconds=5):
        value = predicate()
        assert value, 'not observed'
        return value

    def boundary(self):
        pass


@contextmanager
def driver(module, fake):
    """Give a launcher runner this driver in place of the one it loads from a file."""
    spec = SimpleNamespace(loader=SimpleNamespace(exec_module=lambda _module: None))
    loader = SimpleNamespace(util=SimpleNamespace(spec_from_file_location=lambda *_args: spec,
                                                  module_from_spec=lambda _spec: fake))
    with patch.object(module, 'importlib', loader):
        yield


class RunnerTests(WorkTest):
    def setUp(self):
        super().setUp()
        for name in ('evidence', 'runtime'):
            (self.work / name).mkdir()
        self.source = self.work / 'source'
        for name in ('Configs/defaults.json', 'Scripts/dev/fixtures/launcher-guard-pointer.qml'):
            (self.source / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(HERE.parents[1] / name, self.source / name)

    def guard_pointer(self, status, *, gone=False):
        module = load('launcher-guard-pointer')

        def spawn(*_args, **_kwargs):
            process = child(status, waits_for=None if gone else self.leave)
            if gone:
                process.wait(timeout=30)
            return process

        processes = SimpleNamespace(Popen=spawn, STDOUT=subprocess.STDOUT)
        with patch.multiple(module, ROOT=self.work, subprocess=processes, time=SimpleNamespace(sleep=lambda _s: None)), \
                driver(module, GuardShell(self.leave)), \
                patch.object(sys, 'argv', ['guard', '--source', str(self.source), '--label', 'guard']):
            try:
                outcome = module.main()
            except Exception as error:
                outcome = error
        receipt = self.receipt('evidence/guard/result.json')
        self.assertEqual([case['name'] for case in receipt['cases'] if not case['passed']], [])
        self.assertEqual(len(receipt['cases']), 9)
        return outcome, receipt

    def test_guard_pointer(self):
        outcome, receipt = self.guard_pointer(0)
        self.assertEqual((outcome, receipt['passed'], receipt['complete']), (0, True, True))

    def test_guard_pointer_with_a_failing_shell(self):
        outcome, receipt = self.guard_pointer(23)
        self.assertIn('exit status 23', str(outcome))
        self.assertFalse(receipt['passed'])

    def test_guard_pointer_with_a_shell_that_left_early(self):
        outcome, receipt = self.guard_pointer(0, gone=True)
        self.assertIn('before it was asked', str(outcome))
        self.assertFalse(receipt['passed'])

    def provider_data(self, restoration):
        """Run the provider data cases inside a probe session that ends with restoration()."""
        module = load('launcher-provider-data-e2e')
        typed = []

        def state():
            return dict(count=3, clipboardId='7', index=1, query=typed[-1], selected='Beta', open=False)

        @contextmanager
        def probe_session():
            yield
            self.assertFalse((self.work / 'evidence/data/result.json').exists())
            restoration()

        fake = SimpleNamespace(probe_session=probe_session, state=state, type_text=typed.append,
                               expect=lambda _predicate: state(), opened=lambda *_args: None, chord=lambda *_args: None,
                               closed=lambda: None, flow=SimpleNamespace(
                                   boundary=lambda: None, wait=lambda predicate, *_args: predicate(),
                                   command=lambda *_args: SimpleNamespace(stdout='Beta')))
        with patch.multiple(module, ROOT=self.work, subprocess=SimpleNamespace(run=lambda *_args, **_kwargs: None)), \
                driver(module, fake), patch.dict(os.environ), patch.object(sys, 'argv', ['data', '--label', 'data']):
            try:
                outcome = module.main()
            except Exception as error:
                outcome = error
        return outcome, self.receipt('evidence/data/result.json')

    def test_verdict_waits_for_the_console(self):
        outcome, receipt = self.provider_data(lambda: None)
        self.assertEqual((outcome, receipt['passed']), (0, True))
        shutil.rmtree(self.work / 'evidence/data')

        def broken():
            raise RuntimeError('settings not restored')

        outcome, receipt = self.provider_data(broken)
        self.assertIsInstance(outcome, RuntimeError)
        self.assertEqual((receipt['passed'], len(receipt['cases'])), (False, 2))

    def test_settings_come_back_when_the_probe_does_not(self):
        keys = load('launcher-key-owner-e2e')
        console = dict(settings=dict(viewMode='list'), resets=0)

        def call(method, *args):
            if method == 'reset':
                console['resets'] += 1
                return json.dumps(keys.PROBE_BASELINE if console['resets'] == 1 else dict(keys.PROBE_BASELINE, hidden=True))
            if method == 'setLauncherSettings':
                console['settings'] = json.loads(args[0])
            return json.dumps(console['settings'])

        with patch.multiple(keys, _call=call, closed=lambda: None), self.assertRaises(keys.ProbeRestorationError):
            with keys.probe_session():
                console['settings'] = dict(viewMode='grid')
        self.assertEqual(console['settings'], dict(viewMode='list'))

    def test_record_list_runner_cleans_up_and_reports(self):
        module = load('settings-record-list-owner-regression')
        installed = self.work / 'installed'
        (installed / 'Helpers').mkdir(parents=True)
        helper = installed / 'Helpers/SettingsListCommands.js'
        helper.write_text('try { validateRanges(commands); }')
        fixture = self.source / 'Scripts/dev/fixtures/settings-record-list-editors.qml'
        fixture.write_text('Item {}')

        def broken(*_args, **_kwargs):
            raise subprocess.TimeoutExpired('qs', 45)

        argv = ['record', '--source', self.source, '--installed', installed, '--output', self.work / 'out',
                '--work-root', self.work / 'roots']
        with patch.object(module, 'subprocess', SimpleNamespace(run=broken)), \
                patch.object(sys, 'argv', list(map(str, argv))), self.assertRaises(subprocess.TimeoutExpired):
            module.main()
        self.assertEqual(helper.read_text(), 'try { validateRanges(commands); }')
        self.assertEqual([path.name for path in installed.iterdir()], ['Helpers'])
        self.assertEqual(self.receipt('out/result.json')['status'], 'FAIL')

    def test_runners_publish_after_their_clean_up(self):
        for name, receipt in RUNNERS.items():
            with self.subTest(runner=name):
                text = (HERE / (name + '.py')).read_text()
                main = next(node for node in ast.parse(text).body
                            if isinstance(node, ast.FunctionDef) and node.name == 'main')
                self.assertIn('receipt_run', [ast.unparse(decorator) for decorator in main.decorator_list])
                for quote in '\'"':
                    self.assertNotIn(f'{receipt}{quote}).write_text', text)


class ChooserRunTests(WorkTest):
    @contextmanager
    def chooser_run(self, *, collect=True):
        import filechooser_regression as chooser
        source = self.work / 'source'
        (source / 'Configs').mkdir(parents=True)
        (source / 'Configs/defaults.json').write_text('{"general": {}}')
        for name in ('runtime', 'evidence'):
            (self.work / name).mkdir()
        profile = SimpleNamespace(runtime=self.work / 'runtime', evidence=self.work / 'evidence')
        with patch.multiple(chooser, enter=lambda: None, guest=lambda: None, exact_source=lambda _path: True,
                            current_profile=lambda: profile, profile_env=lambda _path: without_shell_overrides()):
            yield chooser, chooser.Run.session(source, 'run', collect=collect)

    def assert_verdict(self, passed):
        receipt = self.receipt('evidence/run/result.json')
        self.assertEqual((receipt['passed'], receipt['complete']), (passed, passed))
        return receipt

    def test_good_run(self):
        with self.chooser_run() as (_, session), session as run:
            run.launch([sys.executable, '-c', 'import time; time.sleep(600)'], 'service.log')
            run.complete = True
        self.assertIsNotNone(run.processes[0].poll())
        self.assertFalse(run.runtime.exists())
        self.assert_verdict(True)

    def test_runtime_that_cannot_be_removed(self):
        def broken(_path):
            raise OSError('runtime copy still there')

        with self.chooser_run() as (chooser, session), patch.object(chooser.shutil, 'rmtree', broken):
            with self.assertRaisesRegex(OSError, 'still there'), session as run:
                run.complete = True
        self.assertIn('still there', self.assert_verdict(False)['receiptFailure'])

    def test_service_that_does_not_stop(self):
        with self.chooser_run() as (_, session), self.assertRaisesRegex(RuntimeError, 'did not stop'), session as run:
            run.processes.append(child(waits_for=self.leave, ignores_term=True))
            run.commands.append(['service'])
            run.complete = True
        self.assertFalse(run.runtime.exists())
        self.assert_verdict(False)

    def test_failing_body(self):
        with self.chooser_run() as (_, session), self.assertRaisesRegex(AssertionError, 'case'), session as run:
            run.check('case', False)
        self.assertEqual(self.assert_verdict(False)['cases'][0]['case'], 'case')


class ProbeRunnerTests(WorkTest):
    """The runners that judge a probe's log, with programs on PATH that print a good log and then end badly."""
    ENDINGS = ((0, True), (23, False))

    def programs(self, **scripts):
        folder = self.work / 'bin'
        folder.mkdir(exist_ok=True)
        for name, script in scripts.items():
            path = folder / name.replace('_', '-')
            path.write_text(f'#!{sys.executable}\n{script}\n')
            path.chmod(0o755)
        return dict(without_shell_overrides(), PATH=f'{folder}:{os.environ["PATH"]}')

    def probe(self, *lines, status=0, stalls=False):
        """A session wrapper that prints these lines itself instead of starting the probe."""
        return self.programs(qs='', dbus_run_session='import sys, time\n'
                             + ''.join(f'print({line!r}, flush=True)\n' for line in lines)
                             + ('time.sleep(600)\n' if stalls else '') + f'sys.exit({status})')

    def settings_leg(self, *lines, **ending):
        module = load('settings-regression')
        folder = Path(tempfile.mkdtemp(dir=self.work))
        with patch.object(module, 'PROBE_DEADLINE_S', 2 if ending.get('stalls') else 60):
            return module.run_probe_leg(folder, self.probe(*lines, **ending), 'run.log')

    def test_settings_probe(self):
        good = ('PROBE|READY|{}', 'PROBE|SAVED|{}', 'PROBE|DONE|{"bar.position": "top"}')
        self.assertEqual(self.settings_leg(*good)[1:], (0, False))
        for lines, ending, text in (
                (good, dict(status=23), 'exit status 23'), (good, dict(stalls=True), 'did not end in time'),
                (good[:2], {}, 'final values'), ((*good[:2], 'PROBE|DONE|{'), {}, 'final values'),
                (good[1:], {}, 'readiness'), ((*good[:1], 'PROBE|FAIL|{"stage": "save"}', good[2]), {}, 'FAIL')):
            with self.subTest(lines=lines, ending=ending), self.assertRaisesRegex(RuntimeError, text):
                self.settings_leg(*lines, **ending)

    def test_settings_case_selection(self):
        module = load('settings-regression')
        self.assertEqual(module.select_cases('all'), module.CASE_ORDER)
        self.assertEqual(module.select_cases(' clean-start ,'), ['clean-start'])
        for text in ('', ' ', ',', 'no-such-case', 'clean-start,no-such-case'):
            with self.subTest(text=text), self.assertRaises(SystemExit) as raised:
                module.select_cases(text)
            self.assertIn('FATAL', str(raised.exception))

    def test_settings_run_status(self):
        status = load('settings-regression').run_status

        def row(name, value='PASS', executed=True):
            return dict(case=name, status=value, executed=executed)

        self.assertEqual(status(['a', 'b'], [row('a'), row('b')]), 'PASS')
        self.assertEqual(status(['a', 'b'], [row('a'), row('b', 'FAIL')]), 'FAIL')
        for results in ([], [row('a')], [row('a'), row('b', 'NOT_RUN', False)], [row('a'), row('b', executed=False)]):
            with self.subTest(results=results):
                self.assertEqual(status(['a', 'b'], results), 'BLOCKED')
        self.assertEqual(status([], []), 'BLOCKED')

    def with_programs(self, module, env):
        """The guest's compositor socket and PATH, as the two runners below look them up."""
        self.enterContext(patch.dict(os.environ, env))
        self.enterContext(patch.object(module, 'glob', SimpleNamespace(glob=lambda _pattern: ['niri.sock'])))

    def test_catalog(self):
        module = load('builtin-catalog-regression')
        source = self.work / 'source'
        source.mkdir()
        shipped = json.dumps(module.EXPECTED_IDS)
        good = (f'CATALOG|BUILTIN|{shipped}', f'CATALOG|AVAILABLE|{json.dumps([*module.EXPECTED_IDS, "weather"])}')
        for lines, ending, expected in (
                (good, {}, None), (good, dict(status=2), 'exit status 2'), (good[:1], {}, 'AVAILABLE entries never'),
                (good[1:], {}, 'BUILTIN entries never'), ((good[0], 'CATALOG|AVAILABLE|null'), {}, 'not a list'),
                ((good[0], 'CATALOG|AVAILABLE|['), {}, 'not JSON'), (('CATALOG|BUILTIN|[', *good), {}, 'not JSON'),
                ((*good, 'CATALOG|FAIL|sources never loaded'), {}, 'CATALOG|FAIL'),
                ((good[0], 'CATALOG|AVAILABLE|["weather"]'), {}, 'missing from the full'),
                ((good[0], f'CATALOG|AVAILABLE|{json.dumps([*module.EXPECTED_IDS, module.RETIRED_ID])}'), {}, 'retired')):
            with self.subTest(expected=expected):
                self.with_programs(module, self.probe(*lines, **ending))
                failures = []
                module.case_vm(source, self.work, failures)
                self.assertEqual(bool(failures), expected is not None, failures)
                self.assertIn(expected or '', ' '.join(failures))

    def test_ipc_help_probe(self):
        module = load('ipc-help-regression')
        source = self.work / 'source'
        source.mkdir()
        good = ('I18NHELP|LANG|en', 'I18NHELP|TEXT|qs -c atmosphera ipc call cb')
        for lines, status, expected in ((good, 0, None), (good, 2, 'exit status 2'),
                                        ((*good, 'I18NHELP|FAIL|timeout'), 0, 'I18NHELP|FAIL')):
            with self.subTest(expected=expected):
                self.with_programs(module, self.probe(*lines, status=status))
                failures = []
                self.assertEqual(module._run_probe(source, self.work, '', failures),
                                 ('qs -c atmosphera ipc call cb', 'en'))
                self.assertEqual(bool(failures), expected is not None, failures)
                self.assertIn(expected or '', ' '.join(failures))

    def test_plugin_loader_shell(self):
        module = load('plugin-loader-regression')
        for process, expected in ((child(waits_for=self.leave), None), (child(23), 'ended on its own with exit status 23')):
            if expected:
                process.wait(timeout=30)
            failures = []
            module.end_shell('sites shell', process, failures)
            self.assertEqual(bool(failures), expected is not None, failures)
            self.assertIn(expected or '', ' '.join(failures))

    def test_plugin_versions_shell(self):
        module = load('plugin-versions-regression')
        bus = ('import pathlib, sys, time\n'
               'config = next(a.split("=", 1)[1] for a in sys.argv if a.startswith("--config-file="))\n'
               'print(f"unix:path={pathlib.Path(config).parent}/bus,guid=1", flush=True)\ntime.sleep(600)')
        for status, good in self.ENDINGS:
            self.leave.unlink(missing_ok=True)
            shell = (f'import pathlib, sys, time\nwhile not pathlib.Path({str(self.leave)!r}).exists(): time.sleep(.01)\n'
                     f'sys.exit({status})')
            env = self.programs(qs=shell, dbus_daemon=bus)
            probe = module.Probe.__new__(module.Probe)
            probe.work = probe.shell = probe.config = self.work
            probe.env = dict(env, XDG_RUNTIME_DIR=str(self.work), WAYLAND_DISPLAY='wayland-1')
            probe.wait = lambda *_args, **_kwargs: None
            probe.action = lambda _name: self.leave.touch()
            with self.subTest(status=status), patch.dict(os.environ, env):
                if good:
                    with probe.running('case'):
                        pass
                else:
                    with self.assertRaisesRegex(RuntimeError, 'exit status 23'), probe.running('case'):
                        pass


if __name__ == '__main__':
    unittest.main()
