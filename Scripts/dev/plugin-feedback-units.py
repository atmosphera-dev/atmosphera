#!/usr/bin/env python3
"""Exercise the real host feedback and tooltip renderer in a private guest profile."""
import json
import os
from pathlib import Path
import re
import tempfile

from plugin_core_probe import FIXTURES, parse_guest_args, run_probe
from qml_probe import bootstrap_fixture


def main():
    source, out, session = parse_guest_args(__doc__)
    fixture = FIXTURES / "plugin-feedback-units.qml"
    with tempfile.TemporaryDirectory(prefix="fu-", dir=os.environ["TMPDIR"]) as scratch:
        work = Path(scratch)
        entry = work / "fixture.qml"
        entry.write_text(bootstrap_fixture(fixture.read_text().replace('"../../../', '"')))
        rc, log = run_probe(source, work, out, entry, session)
    cases = [json.loads(line.split("FEEDBACK_UNIT|", 1)[1]) for line in log.splitlines() if "FEEDBACK_UNIT|" in line]
    errors = [line for line in log.splitlines() if re.search(r"ReferenceError|TypeError|Cannot assign|Failed to load configuration|is not a type|Binding loop", line)]
    warnings = [line for line in log.splitlines() if "presentationIdentity must be a scalar or live QObject" in line]
    warning_counts = [sum(tag in line for line in warnings) for tag in ("MenuAnchor", "TooltipAnchor")]
    passed = (rc == 0 and len(cases) == 65 and all(case["passed"] for case in cases) and not errors
              and len(warnings) == 6 and warning_counts == [3, 3] and "FEEDBACK_UNITS_DONE|0" in log)
    receipt = dict(passed=passed, exit=rc, cases=cases, errors=errors, identity_warnings=warnings)
    (out / "result.json").write_text(json.dumps(receipt, indent=2))
    print(json.dumps(receipt, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
