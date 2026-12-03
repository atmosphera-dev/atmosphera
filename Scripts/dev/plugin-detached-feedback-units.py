#!/usr/bin/env python3
"""Exercise deferred receipts and native detached leases in a private guest profile."""
import json
import os
from pathlib import Path
import re
import tempfile

from plugin_core_probe import FIXTURES, parse_guest_args, run_probe
from qml_probe import bootstrap_fixture


def main():
    source, out, session = parse_guest_args(__doc__)
    fixture = FIXTURES / "plugin-detached-feedback-units.qml"
    with tempfile.TemporaryDirectory(prefix="m4bu-", dir=os.environ["TMPDIR"]) as scratch:
        work = Path(scratch)
        entry = work / "fixture.qml"
        entry.write_text(bootstrap_fixture(fixture.read_text().replace('"../../../Services/', '"Services/')))
        rc, log = run_probe(source, work, out, entry, session)
    cases = [json.loads(line.split("M4B_UNIT|", 1)[1]) for line in log.splitlines() if "M4B_UNIT|" in line]
    errors = [line for line in log.splitlines() if re.search(r"ReferenceError|TypeError|Cannot assign|Failed to load configuration|is not a type|Binding loop", line)]
    passed = rc == 0 and len(cases) == 47 and all(case["passed"] for case in cases) and not errors and "M4B_UNITS_DONE|0" in log
    receipt = dict(passed=passed, exit=rc, cases=cases, errors=errors)
    (out / "result.json").write_text(json.dumps(receipt, indent=2))
    print(f"M4B_UNITS {'PASS' if passed else 'FAIL'} {sum(case['passed'] for case in cases)}/{len(cases)}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
