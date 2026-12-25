#!/usr/bin/env python3
"""Guest-only: the clipboard watcher follows the database that cliphist itself uses."""
import os
from pathlib import Path
import runpy
import select
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[2]
WATCHER = SOURCE / "Scripts/python/src/clipboard/watch-cliphist.py"


class ClipboardDatabasePath(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "bin").mkdir()

    def program(self, body):
        path = self.root / "bin/cliphist"
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)

    def test_options_are_read_from_either_stream(self):
        watcher = runpy.run_path(str(WATCHER))
        environment = {"HOME": "/user", "CLIPHIST_DB_PATH": "/from environment"}
        for body, expected in (("printf 'version\\t0.7.0\\ndb-path\\t/from config\\n' >&2", "/from config"),
                               ("printf 'version\\t0.7.0\\ndb-path\\t/from config\\n'", "/from config"),
                               ("printf 'version\\t0.7.0\\n' >&2", "/from environment"),
                               ("printf 'db-path\\t/from a failure\\n' >&2; exit 1", "/from environment")):
            with self.subTest(body), patch.dict(os.environ, PATH=f"{self.root / 'bin'}:{os.environ['PATH']}"):
                self.program(body)
                self.assertEqual(watcher["resolve_db_path"](environment, watcher["cliphist_version"]()), Path(expected))

    def receive(self, process):
        self.assertTrue(select.select([process.stdout], [], [], 10)[0], "the watcher reported no change")
        self.assertEqual(os.read(process.stdout.fileno(), 65536).split(b"\n")[0], b"changed")

    def test_a_store_in_the_configured_database_is_noticed(self):
        database = self.root / "elsewhere/history"
        config = self.root / "config/cliphist/config"
        config.parent.mkdir(parents=True)
        config.write_text(f"db-path {database}\n")
        env = {name: value for name, value in os.environ.items() if not name.startswith("CLIPHIST_")}
        env.update(HOME=str(self.root), XDG_CONFIG_HOME=str(self.root / "config"), XDG_CACHE_HOME=str(self.root / "cache"))

        def store(text):
            subprocess.run(["cliphist", "store"], input=text, env=env, check=True, timeout=10)

        store(b"first")
        self.assertTrue(database.is_file(), "cliphist did not use the configured database")
        process = self.enterContext(subprocess.Popen([sys.executable, "-B", str(WATCHER)], env=env, bufsize=0,
                                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE))
        self.addCleanup(process.kill)
        self.receive(process)  # Its first report: the watch is armed.
        store(b"second")
        self.receive(process)
        process.stdin.close()
        self.assertEqual(process.wait(timeout=10), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
