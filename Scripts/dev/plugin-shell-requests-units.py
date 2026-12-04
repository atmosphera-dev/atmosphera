#!/usr/bin/env python3
"""Exercise the shell request policy and adapters in an isolated QML process."""
import json
import os
from pathlib import Path
import re
import tempfile

from plugin_core_probe import FIXTURES, parse_guest_args, run_probe
from qml_probe import bootstrap_fixture


def main():
    source, out, session = parse_guest_args(__doc__)
    fixture = FIXTURES / "plugin-shell-requests-units.qml"
    with tempfile.TemporaryDirectory(prefix="m5u-", dir=os.environ["TMPDIR"]) as scratch:
        work = Path(scratch)
        entry = work / "fixture.qml"
        entry.write_text(bootstrap_fixture(fixture.read_text().replace('"../../../Services/', '"Services/')))
        rc, log = run_probe(source, work, out, entry, session)
    cases = [json.loads(line.split("SHELL_REQUEST_UNIT|", 1)[1])
             for line in log.splitlines() if "SHELL_REQUEST_UNIT|" in line]
    errors = [line for line in log.splitlines() if re.search(
        r"ReferenceError|TypeError|Cannot assign|Failed to load configuration|is not a type|Binding loop", line)]
    passed = rc == 0 and len(cases) == 29 and all(case["passed"] for case in cases) and not errors and "SHELL_REQUEST_UNITS_DONE|0" in log
    (out / "result.json").write_text(json.dumps(dict(passed=passed, exit=rc, cases=cases, errors=errors), indent=2))
    print(f"shell request units: {sum(case['passed'] for case in cases)}/{len(cases)} passed, {len(errors)} QML errors")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
