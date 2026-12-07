#!/usr/bin/env python3
"""Exercise the public desktop type and the CalendarService request owner."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from plugin_core_probe import parse_guest_args, put_json, run_probe


def main():
    source, output, session = parse_guest_args(__doc__)
    with TemporaryDirectory(prefix="cdu-", dir=os.environ["TMPDIR"]) as work:
        rc, log = run_probe(source, Path(work), output, "plugin-calendar-desktop-units.qml", session)
    cases = [json.loads(line.split("CALENDAR_DESKTOP_UNIT|", 1)[1])
             for line in log.splitlines() if "CALENDAR_DESKTOP_UNIT|" in line]
    passed = (rc == 0 and "CALENDAR_DESKTOP_UNITS_DONE|0" in log and bool(cases)
              and all(case["passed"] for case in cases))
    put_json(output / "result.json", {"passed": passed, "exit": rc, "cases": cases})
    print(f"Calendar and desktop units: {sum(case['passed'] for case in cases)}/{len(cases)} passed; qs exit {rc}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
