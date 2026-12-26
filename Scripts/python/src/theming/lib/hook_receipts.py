"""Remember which templates' hooks have succeeded since their output was last written.

An unchanged output needs no hook if this template's present hooks have a receipt
for it. Without one they run, because the app may not have taken the file over yet.
So a lost or unreadable file only makes hooks run once more.
"""

import json
import os
from pathlib import Path


class ReceiptsError(Exception):
    """The receipts could not be saved."""


class HookReceipts:
    """Receipts by output and template, in a file if one is given.

    Without a file nothing is remembered, and nothing is claimed to be owed.
    """

    def __init__(self, path=None):
        self._path = Path(path) if path else None
        # The file may hold receipts that self._outputs does not.
        self._differs = False
        self._outputs = self._load() if self._path else {}

    def owes(self, output, template, hooks):
        """Whether these hooks still have to succeed for the output as it is."""
        return self._path is not None and self._outputs.get(str(output), {}).get(template) != list(hooks)

    def revoke(self, output):
        """Drop every receipt for an output that is about to change. Raises if that can't be saved."""
        if self._path and (self._differs or str(output) in self._outputs):
            self._outputs.pop(str(output), None)
            self._save()

    def drop(self, output, template):
        """Drop one template's receipt, before its hooks run. Raises if that can't be saved."""
        if self._path and (self._differs or template in self._outputs.get(str(output), {})):
            self._outputs.get(str(output), {}).pop(template, None)
            self._save()

    def add(self, output, template, hooks):
        if self.owes(output, template, hooks):
            self._outputs.setdefault(str(output), {})[template] = list(hooks)
            self._save()

    def _load(self):
        try:
            outputs = json.loads(self._path.read_text())
            if isinstance(outputs, dict) and all(isinstance(templates, dict) for templates in outputs.values()):
                return outputs
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            pass
        self._differs = True
        return {}

    def _save(self):
        self._differs = True
        staged = self._path.with_name(f'.{self._path.name}.{os.getpid()}')
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            staged.write_text(json.dumps(self._outputs))
            os.replace(staged, self._path)
        except OSError as error:
            raise ReceiptsError(f'Could not save theme hooks in {self._path}: {error}') from error
        self._differs = False
