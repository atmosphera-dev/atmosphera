"""Measure real surfaces of the shell on an output that a test can resize.

Guest-only. The fixture is the shell.qml of a product tree. Its IPC target "fixture"
has a function state() that answers with a JSON object once it is loaded.
"""
import json
import os
import signal
import subprocess
import time

from qml_probe import bootstrap_fixture
from qml_tree import ERRORS, TreeTest
from sway_output import SwayOutput


class OutputTest(TreeTest):
    limit = 240  # Seconds. It only ends a shell that the test lost.

    def started(self, fixture, size, prepare=None, **extra):
        self.shell = tree = self.tree()
        tree.product_shell()
        if prepare:
            prepare(tree)
        tree.write("shell.qml", bootstrap_fixture(fixture))
        self.output = SwayOutput(tree, *size)
        self.addCleanup(self.output.stop)
        self.env = tree.environment(**extra) | self.output.environment()
        self.log = tree.root / "shell.log"
        with self.log.open("w") as log:
            self.process = subprocess.Popen(["dbus-run-session", "--", "timeout", "--kill-after=2", str(self.limit), "qs", "--no-color", "-p", str(tree.root)],
                                            env=self.env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        self.addCleanup(self.ended, self.process, self.log)
        self.wait(self.state, "the fixture answers")

    def ended(self, process, path):
        """Nothing outlives the case, and nothing went wrong in its log."""
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=20)
        log = path.read_text(errors="replace")
        self.assertEqual([line for line in log.splitlines() if ERRORS.search(line)], [], log[-8000:])

    def text(self):
        return self.log.read_text(errors="replace")[-8000:]

    def request(self, function, *arguments):
        return subprocess.run(["qs", "-p", str(self.shell.root), "ipc", "call", "fixture", function, *arguments],
                              env=self.env, capture_output=True, text=True, timeout=20)

    def call(self, function, *arguments):
        result = self.request(function, *arguments)
        self.assertEqual(result.returncode, 0, f"{function}: {result.stdout}{result.stderr}\n{self.text()}")
        return result.stdout

    def state(self):
        """None while the fixture is still loading: `qs ipc call` then only prints why."""
        answer = self.request("state").stdout
        return json.loads(answer) if answer.startswith("{") else None

    def wait(self, observe, what):
        # The limit only ends a run that will never get there.
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            value = observe()
            if value:
                return value
            self.assertIsNone(self.process.poll(), f"the shell ended before: {what}\n{self.text()}")
            time.sleep(.05)
        self.fail(f"never seen: {what}\n{self.request('state').stdout}\n{self.text()}")

    def settled(self, ready, what):
        """The first state that is ready and doesn't change any more."""
        last = [None]

        def observe():
            state = self.state()
            same, last[0] = state == last[0], state
            return state if state and same and ready(state) else None
        return self.wait(observe, what)
