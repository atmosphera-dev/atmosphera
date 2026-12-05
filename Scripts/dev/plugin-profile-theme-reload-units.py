#!/usr/bin/env python3
"""Verify admission and one-shot delivery of a profile palette reload receipt."""
import json
import os
from pathlib import Path
import tempfile

from plugin_core_probe import parse_guest_args, put_json, run_probe


def main():
    source, output, session = parse_guest_args(__doc__)
    with tempfile.TemporaryDirectory(prefix="m7u-", dir=os.environ["TMPDIR"]) as scratch:
        rc, log = run_probe(source, Path(scratch), output, "plugin-profile-theme-reload-units.qml", session)
    cases = [json.loads(line.split("PROFILE_THEME_RELOAD_UNIT|", 1)[1])
             for line in log.splitlines() if "PROFILE_THEME_RELOAD_UNIT|" in line]
    passed = (rc == 0 and "PROFILE_THEME_RELOAD_UNITS_DONE|0" in log
              and len(cases) == 13 and all(case["passed"] for case in cases))
    put_json(output / "result.json", {"passed": passed, "exit": rc, "cases": cases})
    print(f"profile reload units: {sum(case['passed'] for case in cases)}/{len(cases)} passed; qs exit {rc}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
