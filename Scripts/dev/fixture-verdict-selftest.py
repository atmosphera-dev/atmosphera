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

from fixture_receipts import case_verdict, receipt_run, receipt_scope, stage_progress, stage_receipt  # noqa: E402
from fixture_resources import FixtureResources, OwnedChild, require_success, settle_child, stop_service  # noqa: E402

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


def child(code=0, *, waits_for=None, ignores_term=False):
    """A process that ends with code, once the file it waits for exists."""
    script = ('import pathlib, signal, sys, time\n'
              + ('signal.signal(signal.SIGTERM, signal.SIG_IGN)\n' if ignores_term else '')
              + 'print("ready", flush=True)\n'
              + (f'while not pathlib.Path({str(waits_for)!r}).exists(): time.sleep(.01)\n' if waits_for else '')
              + f'sys.exit({code})\n')
    process = subprocess.Popen([sys.executable, '-u', '-c', script], stdout=subprocess.PIPE, text=True)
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
                            current_profile=lambda: profile, profile_env=lambda _path: dict(os.environ)):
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


if __name__ == '__main__':
    unittest.main()
