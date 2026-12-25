"""How the lock observer ends, and how a proof reads what it saw. No lock, D-Bus or compositor access."""
import json
import subprocess
import time

from fixture_resources import stopped_shell_failure


class ObserverRecord:
    """The observer's event file and its health. The end record and the exit status both come from the errors here."""
    def __init__(self, path):
        self._output = path.open('x')
        self.errors = []

    def emit(self, kind, **values):
        self._output.write(json.dumps(dict(kind=kind, observed=time.monotonic(), **values)) + '\n')
        self._output.flush()

    def fail(self, message):
        """Keep a problem even when it can't be written to the event file."""
        self.errors.append(message)
        try:
            self.emit('observer-error', message=message)
        except Exception as error:
            self.errors.append('could not record an error: ' + repr(error))

    def __enter__(self):
        return self

    def __exit__(self, _type, error, _traceback):
        if error is not None:
            self.fail(repr(error))
        try:
            self.emit('end', passed=not self.errors, errors=self.errors)
        finally:
            self._output.close()
        return False


def settle_follower(name, process, consume, *, timeout=10):
    """Stop a follower and hand its buffered output to consume. One that had already ended missed something."""
    ended = process.poll()
    process.terminate()
    # A follower flushes on termination; waiting without draining its pipe can deadlock once the pipe is full.
    try:
        remaining, _ = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate(timeout=timeout)
        raise RuntimeError(f'{name} did not stop when it was told to') from None
    consume(remaining)
    if ended is not None:
        raise RuntimeError(f'{name} ended on its own with exit status {ended}')
    failure = stopped_shell_failure(name, process.returncode)  # it may have failed just before the signal
    if failure:
        raise RuntimeError(failure)


def settled_events(observer, path, *, timeout=10):
    """Let the observer finish and return everything it saw, if it stayed healthy to the end."""
    if not observer.stdin.closed:
        observer.stdin.close()
    status = observer.wait(timeout=timeout)
    events = [json.loads(line) for line in path.read_text().splitlines()]
    errors = [event['message'] for event in events if event['kind'] == 'observer-error']
    assert not errors, f'continuous observer failed: {errors}'
    assert status == 0, f'continuous observer ended with exit status {status}'
    assert events and events[-1]['kind'] == 'end' and events[-1].get('passed') is True, 'continuous observer has no good end record'
    return events
