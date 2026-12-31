#!/usr/bin/env python3
"""Fixture replies are published whole; socket names do not depend on labels."""
import json
import importlib.util
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

from filechooser_fixture import listing_socket, shell_settings
from filechooser_operation_files import publish_reply


def runner_file_checks(root):
    """A stopped walk must leave a serializable failed case, not an exception."""
    spec = importlib.util.spec_from_file_location("filechooser_units", Path(__file__).with_name("filechooser-units.py"))
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    fixtures, overwrite, extensions = (root / name for name in ("fixtures", "overwrite", "extensions"))
    for folder in (fixtures, overwrite, extensions):
        folder.mkdir()
    (fixtures / "item2.txt").write_bytes(b"x" * 30)
    (fixtures / "item10.png").write_bytes(b"x" * 10)
    for name in ("protected", "other", "third"):
        (overwrite / (name + ".txt")).write_text("ORIGINAL " + name + "\n")
    (extensions / "directory").mkdir()
    (extensions / "protected.png").write_text("protected extension target\n")
    (extensions / "raw").write_text("raw existing target\n")
    early = runner.target_file_case(fixtures, overwrite, extensions)
    result = {"status": "red", "complete": False, "cases": [early], "failures": [early]}
    report = root / "result.json"
    report.write_text(json.dumps(result))
    saved = json.loads(report.read_text())
    results = [
        {"case": "fixtures.runner-files-early-stop", "pass": early["case"] == "request.no-target-file-writes"
         and not early["pass"] and "late-fourth.txt" in early.get("error", "")},
        {"case": "fixtures.runner-files-report", "pass": saved == result and not saved["failures"][0]["pass"]},
    ]
    (overwrite / "late-fourth.txt").write_text("APPEARED fourth\n")
    results.append({"case": "fixtures.runner-files-unchanged",
                    "pass": runner.target_file_case(fixtures, overwrite, extensions)["pass"]})
    (overwrite / "third.txt").write_text("unexpected overwrite")
    results.append({"case": "fixtures.runner-files-changed",
                    "pass": not runner.target_file_case(fixtures, overwrite, extensions)["pass"]})
    (overwrite / "third.txt").unlink()
    crash = [runner.fixture_cases(subprocess.CompletedProcess([], code, out, "Traceback: gone")) for code, out in ((1, ""), (2, "[]"), (0, "{}"))]
    results.append({"case": "fixtures.runner-files-crash", "pass": all(len(rows) == 1 and not rows[0]["pass"] and "gone" in rows[0]["error"] for rows in crash)
                    and runner.fixture_cases(subprocess.CompletedProcess([], 1, "[{}]", "")) == [{}]})
    missing = runner.target_file_case(fixtures, overwrite, extensions)
    results.append({"case": "fixtures.runner-files-missing",
                    "pass": not missing["pass"] and "third.txt" in missing.get("error", "")})
    return results


def checks(root):
    root.mkdir()
    results = []
    target = root / "reply.done"
    original_write = Path.write_text
    observed = []

    def interrupted_write(path, text, *args, **kwargs):
        original_write(path, text[:1])
        observed.append(target.exists())
        return original_write(path, text, *args, **kwargs)

    with patch.object(Path, "write_text", interrupted_write):
        publish_reply(target, {"ok": True, "payload": "x" * 10000})
    results.append({"case": "fixtures.reply-whole", "pass": observed == [False]
                    and json.loads(target.read_text())["ok"]})
    folder = root / ("long-label-" + "x" * 100)
    folder.mkdir()
    before = Path.cwd()
    try:
        listing_socket(folder)
        passed = (folder / "socket").is_socket() and Path.cwd() == before
    except OSError:
        passed = False
    results.append({"case": "fixtures.socket-long-label", "pass": passed})
    try:
        listing_socket(folder)
    except OSError:
        passed = Path.cwd() == before
    else:
        passed = False
    results.append({"case": "fixtures.socket-restores-cwd", "pass": passed})
    entry = "// text\n//@ pragma ShellId app\n//@ pragma Env ONE=1\n//@ pragma Env TWO=2\nimport Quickshell\n"
    results.append({"case": "fixtures.shell-settings", "pass": shell_settings(entry, "import QtQuick\n")
                    == "//@ pragma Env ONE=1\n//@ pragma Env TWO=2\nimport QtQuick\n" and shell_settings("", "x") == "x"})
    results.extend(runner_file_checks(root))
    return results


if __name__ == "__main__":
    rows = checks(Path(sys.argv[1]))
    print(json.dumps(rows))
    raise SystemExit(0 if all(row["pass"] for row in rows) else 1)
