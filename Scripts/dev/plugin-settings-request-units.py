#!/usr/bin/env python3
"""Check itemless plugin settings admission and source selection."""
import json
import os
from pathlib import Path
import tempfile

from plugin_core_probe import FIXTURES, parse_guest_args, put_json, run_probe


def main():
    source, output, session = parse_guest_args(__doc__)
    with tempfile.TemporaryDirectory(prefix="m7s-", dir=os.environ["TMPDIR"]) as scratch:
        fixture = Path(scratch) / "plugin-settings-request-units.qml"
        fixture.write_bytes((FIXTURES / fixture.name).read_bytes().replace(
            b'"../../../Services/Plugins/PluginViewLayout.js"',
            b'"./Services/Plugins/PluginViewLayout.js"', 1))
        rc, log = run_probe(source, Path(scratch), output, fixture, session)
    cases = [json.loads(line.split("SETTINGS_REQUEST_UNIT|", 1)[1])
             for line in log.splitlines() if "SETTINGS_REQUEST_UNIT|" in line]
    passed = rc == 0 and len(cases) == 9 and all(case["passed"] for case in cases)
    put_json(output / "result.json", {"passed": passed, "exit": rc, "cases": cases})
    print(f"settings request units: {sum(case['passed'] for case in cases)}/{len(cases)} passed; qs exit {rc}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
