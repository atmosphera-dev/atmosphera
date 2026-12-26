"""Remember the outputs whose hooks have not succeeded since they were written.

An unchanged output normally needs no hook. It does when the last one failed or
was interrupted, because the app has not taken the file over yet.
"""

import json
import os
from pathlib import Path
import sys


class OwedHooks:
    """The outputs still waiting for their hooks, in a file if one is given."""

    def __init__(self, path=None):
        self._path = Path(path) if path else None
        self._outputs = self._load()

    def __contains__(self, output):
        return str(output) in self._outputs

    def add(self, output):
        if output not in self:
            self._outputs.add(str(output))
            self._save()

    def settle(self, output):
        if output in self:
            self._outputs.remove(str(output))
            self._save()

    def _load(self):
        if not self._path:
            return set()
        try:
            outputs = json.loads(self._path.read_text())
        except (OSError, ValueError):
            return set()
        return {name for name in outputs if isinstance(name, str)} if isinstance(outputs, list) else set()

    def _save(self):
        if not self._path:
            return
        staged = self._path.with_name(f'.{self._path.name}.{os.getpid()}')
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            staged.write_text(json.dumps(sorted(self._outputs)))
            os.replace(staged, self._path)
        except OSError as error:
            print(f'Could not remember theme hooks in {self._path}: {error}', file=sys.stderr)
