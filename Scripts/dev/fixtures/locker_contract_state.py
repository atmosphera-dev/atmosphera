"""Requests and native child facts of the reference Locker1 service.

No bus and no processes here: the service passes them in. Secure and
authenticated are facts about one native child, so they live in its Occurrence
and end with it. A request keeps its last state after its child is gone.
"""
import json
import re

REQUEST_ID = re.compile(r'[A-Za-z0-9._:-]{1,128}')


class Refused(Exception):
    """A request the service does not take; error is the contract's error name."""

    def __init__(self, error, message):
        super().__init__(message)
        self.error = error


class Occurrence:
    """One native lock client, from its start until its exit is settled."""

    def __init__(self):
        self.process = None
        self.secure = False
        self.authenticated = False
        self.partial = b''
        self.owed = []  # requests that joined a secure lock and wait for their Secured

    def events(self, chunk):
        """The complete events up to this chunk; a cut line waits for the next one."""
        *lines, self.partial = (self.partial + chunk).split(b'\n')
        return [json.loads(line)['event'] for line in lines]


class Request:
    def __init__(self, occurrence, state):
        self.occurrence = occurrence
        self.state = state


class LockContract:
    """start(occurrence) starts a native client or raises; later(call) runs call
    after the current reply; secured(id) and unlocked(id) emit the signals."""

    def __init__(self, start, later, secured, unlocked):
        self.start = start
        self.later = later
        self.secured = secured
        self.unlocked = unlocked
        self.requests = {}
        self.current = None
        self.ending = False

    def state(self, request_id):
        request = self.requests.get(request_id)
        return request.state if request else 'unknown'

    def join(self, request_id=None):
        """Start a lock or join the running one. True if request_id is new.
        A known ID never starts another client, whatever became of its own."""
        if request_id is not None and not REQUEST_ID.fullmatch(request_id):
            raise Refused('InvalidRequest', 'invalid request ID')
        if request_id in self.requests:
            self.repeat_secured(request_id)
            return False
        if self.ending:
            raise Refused('Ended', 'lock is ending')
        if self.current is None:
            self.acquire(request_id)
        if request_id is None:
            return False
        self.requests[request_id] = Request(self.current, 'secure' if self.current.secure else 'pending')
        self.repeat_secured(request_id)
        return True

    def acquire(self, request_id):
        occurrence = Occurrence()
        try:
            self.start(occurrence)
        except Exception:
            if request_id is not None:
                self.requests[request_id] = Request(occurrence, 'failed')
            raise
        self.current = occurrence

    def is_secure(self, request_id):
        request = self.requests[request_id]
        return request.state == 'secure' and request.occurrence is self.current

    def repeat_secured(self, request_id):
        """Secured for a lock that is secure already, after the reply. If the lock ends
        before that, exited() decides whether it is still sent."""
        occurrence = self.current

        def emit():
            if request_id in occurrence.owed:
                occurrence.owed.remove(request_id)
                self.secured(request_id)
        if self.is_secure(request_id) and request_id not in occurrence.owed:
            occurrence.owed.append(request_id)
            self.later(emit)

    def observe(self, occurrence, event):
        if occurrence is not self.current:
            return
        if event == 'locked':
            occurrence.secure = True
            for request_id in self.settle(occurrence, ('pending',), 'secure'):
                self.secured(request_id)
        elif event == 'authenticated-unlock':
            occurrence.authenticated = True
            self.ending = True

    def exited(self, occurrence, status):
        """The client's output ended and its exit status is known."""
        if occurrence is not self.current:
            return
        self.current = None
        # Exit 0 follows unlock_and_destroy plus a display round trip.
        unlocked = self.settle(occurrence, ('secure',), 'unlocked') if occurrence.authenticated and status == 0 else []
        self.settle(occurrence, ('pending', 'secure'), 'failed')
        owed, occurrence.owed = occurrence.owed, []
        for request_id in unlocked:
            # Unlocked always follows Secured, also for a request that just joined.
            if request_id in owed:
                self.secured(request_id)
            self.unlocked(request_id)

    def settle(self, occurrence, states, state):
        """Move this client's requests from one of states to state; the moved IDs."""
        moved = [request_id for request_id, request in self.requests.items()
                 if request.occurrence is occurrence and request.state in states]
        for request_id in moved:
            self.requests[request_id].state = state
        return moved
