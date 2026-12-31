#!/usr/bin/env python3
"""Exercise the exact embedded save validation worker with disappearing targets."""
import contextlib
import io
import json
from pathlib import Path
import re
import sys
from unittest.mock import patch
from types import SimpleNamespace


def validate(code, stat_error, remains, value="/folder/file"):
    output = io.StringIO()
    # The first isfile succeeds; the following stat loses the race. No fixture
    # or disk mutation is needed, and the production worker runs unmodified.
    with patch("sys.argv", ["worker", json.dumps(["save", False, "/folder", [value]])]), \
            patch("os.path.isdir", return_value=True), \
            patch("os.access", return_value=True), \
            patch("os.path.isfile", return_value=True), \
            patch("os.path.lexists", side_effect=[True, remains]), \
             patch("os.stat", side_effect=stat_error if isinstance(stat_error, BaseException) else None,
                   return_value=stat_error), contextlib.redirect_stdout(output):
        exec(compile(code, "FileRequest._validateCode", "exec"), {})
    return json.loads(output.getvalue())


def main():
    source = Path(sys.argv[1])
    qml = (source / "Services/Files/FileRequest.qml").read_text()
    body = re.search(r"readonly property string _validateCode: Paths.readerCode\(Quickshell.shellDir, `\n(.*?)`\)", qml, re.S).group(1)
    code = "import sys\nsys.path.insert(0, " + repr(str(source / "Scripts/python/src/filechooser")) + ")\nfrom locations import path_bytes, path_value\n" + body
    gone = validate(code, FileNotFoundError("gone"), False)
    dangling = validate(code, FileNotFoundError("broken link"), True)
    denied = validate(code, PermissionError("private raw OS text"), True)
    facts = SimpleNamespace(st_size=14, st_mtime=1000)
    uri = "file:///folder/space%20%FF.txt"
    exact = validate(code, facts, True, uri)
    text = validate(code, facts, True, "/folder/plain.txt")
    cases = [
        {"case": "overwrite.worker-vanished-not-replacement",
         "pass": gone == {"ok": True, "replacements": [], "replacementItems": [], "writable": True}},
        {"case": "overwrite.worker-dangling-refused", "pass": dangling == {"ok": False, "error": "cannot-replace"}},
        {"case": "overwrite.worker-stable-error-key", "pass": denied == {"ok": False, "error": "cannot-replace"}},
        {"case": "overwrite.worker-exact-location-facts",
         "pass": exact == {"ok": True, "replacements": [uri], "replacementItems": [
             {"path": uri, "name": "space \ufffd.txt", "size": 14, "modified": 1000000, "directory": False}], "writable": True}},
        {"case": "overwrite.worker-text-location-facts",
         "pass": text == {"ok": True, "replacements": ["/folder/plain.txt"], "replacementItems": [
             {"path": "/folder/plain.txt", "name": "plain.txt", "size": 14, "modified": 1000000, "directory": False}], "writable": True}},
    ]
    print(json.dumps(cases))
    return 0 if all(case["pass"] for case in cases) else 1


if __name__ == "__main__":
    sys.exit(main())
