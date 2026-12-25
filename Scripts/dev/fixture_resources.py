"""Lexical ownership for regression-driver resources and teardown evidence."""
from functools import partial
import os
import signal
import subprocess
import threading
import time
import uuid
from pathlib import Path

from guest_profile import protect_owned_process


def child_failure(name, returncode, *, timed_out=False):
    """What went wrong with the end of a child that ends by itself, or None after status 0."""
    if timed_out:
        return f'{name} did not end in time (exit status {returncode})'
    if returncode != 0:
        return f'{name} ended with exit status {returncode}'
    return None


def require_success(name, returncode, *, timed_out=False):
    """Raise unless a child that ends by itself did so with status 0."""
    failure = child_failure(name, returncode, timed_out=timed_out)
    if failure:
        raise RuntimeError(failure)


def run_probe(name, argv, log_path, *, env, timeout):
    """Run a probe that ends by itself. Return its log and what went wrong with its end, if anything.

    One that doesn't end in time is stopped with everything it started, so the next one finds nothing in its way.
    """
    process = subprocess.Popen(argv, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                               errors='replace', start_new_session=True)
    try:
        output, errors = process.communicate(timeout=timeout)
        failure = child_failure(name, process.returncode)
    except subprocess.TimeoutExpired:
        failure = child_failure(name, None, timed_out=True)
        try:
            end_process_group(name, process)
        except RuntimeError as error:
            failure += f'; {error}'
        output, errors = process.communicate(timeout=10)
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
    log = output + errors
    log_path.write_text(log)
    return log, failure


def settle_child(name, process, *, request=None, timeout=10):
    """Reap a child that ends by itself, or after request(), and raise unless it then ended with status 0.

    A child that was gone before it was asked, or had to be stopped, failed even if its status is 0.
    """
    failures = []
    if request is not None:
        if process.poll() is not None:
            failures.append(RuntimeError(f'{name} had ended before it was asked to'))
        else:
            try:
                request()
            except Exception as error:
                failures.append(error)
    timed_out = False
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        # `timeout --kill-after=5` forwards TERM and needs its own five seconds.
        for stop in (process.terminate, process.kill):
            stop()
            try:
                process.wait(timeout=10)
                break
            except subprocess.TimeoutExpired:
                continue
    try:
        require_success(name, process.returncode, timed_out=timed_out)
    except RuntimeError as error:
        failures.append(error)
    if len(failures) == 1:
        raise failures[0]
    if failures:
        raise ExceptionGroup(f'{name} did not end well', failures)


def stop_service(name, process, *, timeout=5):
    """Stop a child that runs until its owner ends it. Its status says nothing, but it has to go when told."""
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=timeout)
        raise RuntimeError(f'{name} did not stop when it was told to') from None


def group_members(group):
    """The processes of a group that still run. One that has ended but wasn't reaped yet doesn't count.

    A shell whose first thread has ended also shows as a zombie, but its other threads still hold its files.
    """
    members = []
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():
            continue
        try:
            fields = (entry / 'stat').read_text().rsplit(')', 1)[1].split()
        except (FileNotFoundError, ProcessLookupError):
            continue
        state, owner, threads = fields[0], int(fields[2]), int(fields[17])
        if owner == group and (state not in 'ZX' or threads > 1):
            members.append(int(entry.name))
    return members


def _wait_for_group(process, timeout):
    deadline = time.monotonic() + timeout
    while process.poll() is None or group_members(process.pid):
        if time.monotonic() >= deadline:
            return False
        time.sleep(.05)
    return True


def stopped_shell_failure(name, returncode):
    """What went wrong with a shell that was ended by a signal, or None.

    The signal ends the first process itself, or its wrapper reports it as 128 + 15.
    """
    if returncode in (0, -signal.SIGTERM, 128 + signal.SIGTERM):
        return None
    return f'{name} ended with exit status {returncode}'


def end_process_group(name, process, *, timeout=20):
    """End a shell, started in its own session, that runs until its owner is done with it.

    Returns when no process of its group is left: the first one ends before the shell behind it does, and a new
    shell is refused while the old one runs. It failed if it was already gone, ignored the signal, or crashed.
    """
    gone = process.poll() is not None
    for sent in (signal.SIGTERM, signal.SIGKILL):
        if not gone or group_members(process.pid):
            try:
                os.killpg(process.pid, sent)
            except ProcessLookupError:
                pass
        if _wait_for_group(process, timeout):
            break
    else:
        raise RuntimeError(f'{name} is still running after it was killed: {group_members(process.pid)}')
    if gone:
        raise RuntimeError(f'{name} ended on its own with exit status {process.returncode}')
    if sent == signal.SIGKILL:
        raise RuntimeError(f'{name} did not stop when it was told to')
    failure = stopped_shell_failure(name, process.returncode)
    if failure:
        raise RuntimeError(failure)


class OwnedChild:
    """A child that must end with status 0. It is settled once: during the run, or else by its resources."""
    def __init__(self, resources, name, process, *, request, timeout=10):
        self.name, self.process = name, process
        self._request, self._timeout = request, timeout
        self._settled = False
        resources.defer(self._finish)

    def quit(self):
        """Ask the child to leave."""
        self._settle(self._request)

    def left(self):
        """Settle a child that something else has ended."""
        self._settle(None)

    def _settle(self, request):
        self._settled = True
        settle_child(self.name, self.process, request=request, timeout=self._timeout)

    def _finish(self):
        if not self._settled:
            self.quit()


class FixtureResources:
    def __init__(self):
        self._cleanup = []

    def __enter__(self):
        return self

    def __exit__(self, _type, primary, _traceback):
        failures = []
        while self._cleanup:
            try:
                self._cleanup.pop()()
            except BaseException as error:
                failures.append(error)
        if failures:
            if primary is None and len(failures) == 1:
                raise failures[0]
            raise BaseExceptionGroup('fixture execution and cleanup failed',
                                     ([primary] if primary is not None else []) + failures) from None
        return False

    def close(self):
        self.__exit__(None, None, None)

    def defer(self, callback, *args, **kwargs):
        self._cleanup.append(partial(callback, *args, **kwargs))

    def open(self, path, *args, **kwargs):
        stream = path.open(*args, **kwargs)
        self.defer(stream.close)
        return stream

    def spawn(self, argv, *, timeout=5, guard_factory=protect_owned_process, **kwargs):
        return self._spawn(argv, timeout, guard_factory, **kwargs)

    def spawn_direct(self, argv, *, timeout=5, **kwargs):
        """Own only the direct child, e.g. when observing a descendant's fate."""
        return self._spawn(argv, timeout, None, **kwargs)

    def _spawn(self, argv, timeout, guard_factory, **kwargs):
        proc = subprocess.Popen(argv, start_new_session=guard_factory is not None, **kwargs)
        self.defer(proc.wait, timeout=timeout)
        guard = None

        def stop():
            if guard is None:
                # Identity capture itself failed. Only the direct Popen child
                # is owned; never signal an unverified process group.
                proc.terminate()
            else:
                guard.terminate()

        self.defer(stop)
        if guard_factory is not None:
            guard = guard_factory(proc)
        return proc

    def thread(self, target, *, stop=None, daemon=None, timeout=5):
        worker = threading.Thread(target=target, daemon=daemon)
        worker.start()

        def join():
            worker.join(timeout=timeout)
            if worker.is_alive():
                raise RuntimeError('fixture worker did not exit')

        self.defer(join)
        if stop is not None:
            self.defer(stop)
        return worker

    def serve(self, server, *, daemon=None, interrupt=None, release=None):
        # Binding owns a socket even if the worker cannot be constructed or started.
        self.defer(server.server_close)
        self.thread(server.serve_forever, stop=interrupt or server.shutdown, daemon=daemon)
        if release is not None:
            self.defer(release)
        return server


def start_private_bus(resources, socket_root, log_path, *, publish=None, **details):
    """Start the private bus, owning process and log before readiness or receipts."""
    # AF_UNIX addresses must not inherit the nested case-directory length.
    socket = socket_root / ('psh-bus-' + uuid.uuid4().hex[:12])
    address = 'unix:path=' + str(socket)
    receipt = None

    def mark_joined():
        if receipt is not None and process.returncode is not None:
            publish(dict(receipt, joined=True, returncode=process.returncode))

    if publish is not None:
        resources.defer(mark_joined)
    log = resources.open(log_path, 'w')
    process = resources.spawn(['/usr/bin/dbus-daemon', '--session', '--nofork', '--address=' + address],
                              stdout=log, stderr=subprocess.STDOUT)
    for _ in range(200):
        if socket.exists():
            break
        time.sleep(.01)
    else:
        raise RuntimeError('private bus unavailable')
    if publish is not None:
        stat = (Path('/proc') / str(process.pid) / 'stat').read_text()
        receipt = dict(details, pid=process.pid, start=stat.split(') ', 1)[1].split()[19], address=address, joined=False)
        publish(receipt)
    return address
