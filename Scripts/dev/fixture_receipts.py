"""The outer fixture invocation owns publication of its verdict receipts.

Fixtures stage verdict data in memory. Logs, native disk witnesses and progress
are not final receipts; they can still be collected during a run. An in-process
child can hand its staged data to its caller without publishing to disk.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from functools import wraps
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from types import SimpleNamespace


_receipts = ContextVar('fixture_receipts', default=None)
_nonpassing = frozenset({'FAIL', 'BLOCKED', 'SKIP', 'SKIPPED'})


def stage_receipt(path, value):
    pending = _receipts.get()
    if pending is None:
        raise RuntimeError('fixture verdict requires a receipt_run scope')
    pending[Path(path).absolute()] = deepcopy(value)


def staged_receipt(path):
    """Read an in-process child's data, not a prematurely published verdict."""
    pending = _receipts.get()
    if pending is None:
        raise RuntimeError('reading a staged verdict requires a receipt_run scope')
    return deepcopy(pending[Path(path).absolute()])


def _publish(path, value):
    text = json.dumps(value, indent=2) + '\n'
    with NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as output:
        scratch = Path(output.name)
        try:
            output.write(text)
            output.close()
            scratch.replace(path)
        finally:
            scratch.unlink(missing_ok=True)


def failed_receipt(value, failure, *, unfinished):
    """The verdict of a run that failed after it had staged value; it may no longer say passed."""
    status = value.get('status')
    flags = ('passed', 'complete') if unfinished else ('passed',)
    return dict(value, status=status if status in _nonpassing else 'FAIL', receiptFailure=failure,
                **{flag: False for flag in flags if flag in value})


def stage_progress(path, cases, **details):
    """Keep the cases seen so far. Until the run stages its verdict, this one says it is unfinished."""
    value = dict(details, passed=False, complete=False, cases=cases)
    stage_receipt(path, value)
    Path(path).with_name('progress.json').write_text(json.dumps(value, indent=2) + '\n')


def case_verdict(cases, expected, *, key='name', **details):
    """Judge a finished run: each expected case ran exactly once, nothing else ran, and all passed."""
    names = [case.get(key) for case in cases]
    complete = bool(cases) and sorted(map(str, names)) == sorted(map(str, expected))
    return dict(details, passed=complete and all(case['passed'] is True for case in cases), complete=complete,
                missing=[name for name in expected if name not in names], cases=cases)


@contextmanager
def receipt_scope():
    """Publish the staged verdicts once the body and all its clean-up have ended.

    The body reports a failure it doesn't raise through the yielded object's `failure`.
    """
    parent = _receipts.get()
    pending = {}
    token = _receipts.set(pending)
    outcome = SimpleNamespace(failure=None)

    def finish(failure, *, unfinished):
        if failure is not None:
            for path, value in pending.items():
                pending[path] = failed_receipt(value, failure, unfinished=unfinished)
        if parent is not None:
            parent.update(pending)
        else:
            for path, value in pending.items():
                _publish(path, value)

    try:
        try:
            yield outcome
        except BaseException as error:
            try:
                finish(None if isinstance(error, SystemExit) and error.code in (None, 0) else repr(error),
                       unfinished=True)
            except Exception as publish_error:
                error.add_note(f'could not publish fixture verdict: {publish_error!r}')
            raise
        finish(outcome.failure, unfinished=False)
    finally:
        _receipts.reset(token)


def receipt_run(body):
    """Publish after the body returns or unwinds, including its finalizers."""
    @wraps(body)
    def run(*args, **kwargs):
        with receipt_scope() as outcome:
            result = body(*args, **kwargs)
            if type(result) is int and result != 0:
                outcome.failure = f'exit status {result}'
            return result

    return run
