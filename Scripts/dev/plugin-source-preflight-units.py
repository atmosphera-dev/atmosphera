#!/usr/bin/env python3
"""Native source preflight worker and receipt units."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from plugin_core_probe import parse_guest_args, put_json, require
from plugin_native_load_probe import observe, prepare_profile


FIXTURES = Path(__file__).resolve().parent / "fixtures" / "plugin-source-policy"


class Preflight(unittest.TestCase):
    def setUp(self):
        self.scratch = Path(self.enterContext(tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"])))
        self.payload = self.scratch / "payload"
        self.payload.mkdir()

    def worker(self, root):
        result = subprocess.run([sys.executable, "-B", str(self.entry), "--root", str(root)],
                                check=True, capture_output=True, text=True)
        self.assertEqual(result.stderr, "")
        return json.loads(result.stdout)

    def test_shared_retirement_and_exact_receipt(self):
        retired = FIXTURES / "retired" / "fixture-retired"
        shutil.copyfile(retired / "Legacy.qml", self.payload / "Zulu.qml")
        lib = self.payload / "lib"
        lib.mkdir()
        shutil.copyfile(retired / "Legacy.qml", lib / "Legacy.qml")
        self.assertEqual(self.worker(self.payload), {"status": "retired-route", "findings": [
            {"file": name, "line": 5, "route": "qs.Commons.AtmoColor", "replacement": "pluginApi.theme"}
            for name in ("Zulu.qml", "lib/Legacy.qml")
        ]})

    def test_empty_assets_and_quickshell_lint_only(self):
        (self.payload / "theme.svg").touch()
        self.assertEqual(self.worker(self.payload), {"status": "accepted"})
        self.assertEqual(self.worker(FIXTURES / "denied" / "fixture-denied"), {"status": "accepted"})
        self.assertEqual(self.worker(FIXTURES / "allowed" / "fixture-allowed"), {"status": "accepted"})

    def test_linked_sources_and_directories_are_not_admitted(self):
        retired = FIXTURES / "retired/fixture-retired"
        for name in ("External.qml", "helper.js", "helper.mjs", "qmldir", "lib"):
            with self.subTest(name=name):
                link = self.payload / name
                link.symlink_to(retired if name == "lib" else retired / "Legacy.qml")
                try:
                    self.assertEqual(self.worker(self.payload), {"status": "check-error"})
                finally:
                    link.unlink()

    def test_selected_root_alias_and_contained_test_source(self):
        alias = self.scratch / "working-copy"
        alias.symlink_to(self.payload, target_is_directory=True)
        (self.payload / "icon.svg").touch()
        (self.payload / "icon-link.svg").symlink_to("icon.svg")
        self.assertEqual(self.worker(self.payload), {"status": "accepted"})
        self.assertEqual(self.worker(alias), {"status": "accepted"})
        directory = self.payload / "in-payload-tests"
        directory.mkdir()
        shutil.copyfile(FIXTURES / "retired/fixture-retired/Legacy.qml", directory / "tst_legacy.qml")
        self.assertEqual(self.worker(alias)["findings"][0]["file"], "in-payload-tests/tst_legacy.qml")

    def test_io_and_input_are_not_policy_findings(self):
        self.assertEqual(self.worker(Path("relative")), {"status": "check-error"})
        self.assertEqual(self.worker(self.payload / "absent"), {"status": "check-error"})
        loop = self.scratch / "loop"
        loop.symlink_to(loop)
        self.assertEqual(self.worker(loop), {"status": "check-error"})
        private = self.payload / "private"
        private.mkdir(mode=0)
        try:
            self.assertEqual(self.worker(self.payload), {"status": "check-error"})
        finally:
            private.chmod(0o700)
        (self.payload / "Bad.qml").write_bytes(b"\xff")
        self.assertEqual(self.worker(self.payload), {"status": "check-error"})


def native_units(source, output, session):
    with tempfile.TemporaryDirectory(prefix="m7b-units-", dir=os.environ["TMPDIR"]) as scratch:
        work = Path(scratch)
        prepare_profile(work, {})
        with observe(source, work, output, session, retired_route_mode="enforce") as probe:
            decoded = json.loads(probe.ipc("sourceUnits"))
            stale = json.loads(probe.ipc("sourceSettlement", "true"))
            current = json.loads(probe.ipc("sourceSettlement", "false"))
            result = probe.wait("result", lambda row: row is not None)
            put_json(output / "native-units.json", dict(decoded=decoded, stale=stale, current=current, result=result))
            require(len(decoded) == 10 and all(decoded.values()), decoded)
            require(stale == dict(settled=True, done=False, error="", replacementIntact=True, api=False), stale)
            require(current["settled"] and current["done"] and not current["api"] and
                    "Legacy.qml:5" in current["error"], current)
            require(result["status"] == "failed" and result["error"]["code"] == "plugin-retired-route" and
                    result["error"]["findings"] == [dict(file="Legacy.qml", line=5, route="route", replacement="replacement")], result)
            require(current["error"] == "Cannot load local:m7b-settlement-unit: Legacy.qml:5: retired plugin route route; use replacement", current)
    print("native preflight units: 10 decoder + current, duplicate and superseded settlement passed")


def main():
    source, output, session = parse_guest_args(__doc__)
    Preflight.entry = source / "Scripts/python/plugin-source-preflight.py"
    with (output / "worker.log").open("w") as log:
        result = unittest.TextTestRunner(stream=log, verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(Preflight))
    print((output / "worker.log").read_text(), end="")
    if not result.wasSuccessful():
        return 1
    native_units(source, output, session)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
