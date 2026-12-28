"""Remember which templates' hooks have succeeded for the present content of their output.

An unchanged output needs no hook if this template's present hooks have a receipt
for that content. Without one they run, because the app may not have taken the file
over yet. So a lost or unreadable file only makes hooks run once more.

A receipt says that these hooks were the last to run for that content. It goes before
the output is written and before the hooks run. The content alone would not do: if
someone else changed the file and we write it back, the old receipt fits again, but
the app may have what was there in between.
"""

import hashlib
import json
import os
from pathlib import Path


class ReceiptsError(Exception):
    """The receipts could not be saved."""


def content_digest(text):
    return hashlib.sha256(text.encode('utf-8', 'surrogatepass')).hexdigest()


def is_entry(entry):
    """Whether a value read from the file holds the receipts of one output."""
    return isinstance(entry, dict) and isinstance(entry.get('content'), str) and isinstance(entry.get('hooks'), dict)


class HookReceipts:
    """Receipts by output and template, in a file if one is given.

    Without a file nothing is remembered, and nothing is claimed to be owed.
    """

    def __init__(self, path=None):
        self._path = Path(path) if path else None
        # What the file holds: {output: {'content': digest, 'hooks': {template: hooks}}}.
        self._outputs = {}
        # The file is there but can't be read, so any receipt may be in it.
        self._unreadable = False
        if self._path:
            self._load()

    def owes(self, output, template, hooks, text):
        """Whether these hooks still have to succeed for the output with this text."""
        return self._path is not None and self._hooks_for(output, text).get(template) != list(hooks)

    def withdraw_all(self, output):
        """Drop every receipt for an output that is about to be written. Raises if that can't be saved."""
        if self._unreadable or str(output) in self._outputs:
            self._save(output, None)

    def withdraw(self, output, template, text):
        """Drop the receipt of a template whose hooks are about to run. Raises if that can't be saved.

        Receipts for another content than this text go as well.
        """
        others = self._hooks_for(output, text)
        others.pop(template, None)
        if not others:
            self.withdraw_all(output)
        elif template in self._hooks_for(output, text):
            self._save(output, self._entry(others, text))

    def add(self, output, template, hooks, text):
        if self.owes(output, template, hooks, text):
            self._save(output, self._entry({**self._hooks_for(output, text), template: list(hooks)}, text))

    def _hooks_for(self, output, text):
        """A copy of the receipts for an output with this text."""
        entry = self._outputs.get(str(output))
        return dict(entry['hooks']) if entry and entry['content'] == content_digest(text) else {}

    @staticmethod
    def _entry(hooks, text):
        return {'content': content_digest(text), 'hooks': hooks}

    def _load(self):
        try:
            outputs = json.loads(self._path.read_text())
        except (FileNotFoundError, ValueError):
            return
        except OSError:
            self._unreadable = True
            return
        if isinstance(outputs, dict):
            self._outputs = {output: entry for output, entry in outputs.items() if is_entry(entry)}

    def _save(self, output, entry):
        """Save with this entry for the output, None for none. If that fails, nothing has changed."""
        outputs = {**self._outputs, str(output): entry}
        if entry is None:
            del outputs[str(output)]
        staged = self._path.with_name(f'.{self._path.name}.{os.getpid()}')
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            staged.write_text(json.dumps(outputs))
            os.replace(staged, self._path)
        except OSError as error:
            raise ReceiptsError(f'Could not save theme hooks in {self._path}: {error}') from error
        self._outputs = outputs
        self._unreadable = False
