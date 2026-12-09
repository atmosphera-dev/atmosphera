#!/usr/bin/env python3
"""Observe claimed update payloads across collection and owner turnover."""

import hashlib
import json
import re
import tempfile
import time
from pathlib import Path

from plugin_core_probe import manifest, parse_guest_args, put_json, require, run_probe


CASES = {
    "slow-owner": ("both payloads survive successive updates", "acknowledgement prunes only the unselected payload",
                   "released capture expires before version reuse", "target removal releases outstanding captures"),
    "owner-reload": ("owner unloaded before activation receipt", "pending event redelivered", "old callback cannot release redelivery"),
    "ordered-replay": ("empty replay completes asynchronously", "replay precedes rollback and fresh reselect", "replay complete follows ordered delivery",
                       "acknowledging replay leaves newer records intact"),
}

# Only the fixture shell's entry point is wrapped. Delegate to the unchanged
# source worker with its imports in place; delay either side of its transaction.
STORE_BARRIER = '''
import os
from pathlib import Path
import subprocess
import sys
import time

work = Path(os.environ["RETENTION_WORK"])
case, action = os.environ["RETENTION_CASE"], sys.argv[1]
target = len(sys.argv) > 3 and sys.argv[3] == os.environ["RETENTION_TARGET"]

def barrier(ready, release):
    (work / ready).touch()
    deadline = time.monotonic() + 12
    while not (work / release).exists():
        if time.monotonic() >= deadline:
            sys.exit("fixture did not signal " + release)
        time.sleep(.025)

if case == "ordered-replay" and action == "capture-hold" and target:
    barrier("hold-started", "release-hold")
result = subprocess.run([sys.executable, os.environ["RETENTION_STORE"], *sys.argv[1:]], capture_output=True)
if case == "owner-reload" and action == "activate" and target and result.returncode == 0 and not (work / "activation-written").exists():
    barrier("activation-written", "release-receipt")
sys.stdout.buffer.write(result.stdout)
sys.stderr.buffer.write(result.stderr)
sys.exit(result.returncode)
'''

# The probe changes only the local catalog payload; installed bytes are always
# copied and selected by the actual shell's install store.
NEXT_VERSION = '''
import json
from pathlib import Path
import sys

payload, version = Path(sys.argv[1]), sys.argv[2]
file = payload / "manifest.json"
info = json.loads(file.read_text())
info["version"] = version
file.write_text(json.dumps(info))
(payload.parent / "registry.json").write_text(json.dumps({"plugins": [info]}))
(payload / "marker").write_text(version)
'''


def check(source, work, output, env, case):
    config = work / "config"
    catalog = work / "catalog"
    payload = catalog / "retention-target"
    url = catalog.as_uri()
    target = hashlib.sha256(url.encode()).hexdigest()[:6] + ":retention-target"
    manifest(payload, "retention-target", "1.1.0")
    (payload / "marker").write_text("1.1.0")
    put_json(catalog / "registry.json", {"plugins": [json.loads((payload / "manifest.json").read_text())]})
    for key, name in [("retention-owner", "retention-owner"), (target, "retention-target")]:
        folder = config / "plugins" / key
        manifest(folder / "1.0.0", name, "1.0.0")
        put_json(folder / ".versions.json", {"active": "1.0.0", "previous": None})
    manifest(work / "working", "retention-target", "1.0.0")
    put_json(config / "plugins.json", {"version": 6, "states": {
        target: {"enabled": True, "sourceUrl": url},
        "retention-owner": {"enabled": True, "sourceUrl": None},
    }, "sources": [{"name": "Retention fixture", "url": url, "enabled": True}]})
    github = work / "github.json"
    put_json(github, {"version": "0.0.0", "qsVersion": "0.0.0", "timestamp": int(time.time())})
    (work / "next-version.py").write_text(NEXT_VERSION)
    entry = "Scripts/python/plugin-install-store.py"
    replacements = None
    if case in ("owner-reload", "ordered-replay"):
        wrapper = work / "barrier.py"
        wrapper.write_text(STORE_BARRIER)
        replacements = {entry: wrapper}
    rc, log = run_probe(source, work, output, "plugin-update-retention-probe.qml", dict(
        env, ATMOSPHERA_GITHUB_FILE=str(github), RETENTION_WORK=str(work),
        RETENTION_STORE=str(source / entry), RETENTION_TARGET=target, RETENTION_CASE=case), replacements)
    passed = tuple(re.findall(r"UPDATE_RETENTION_PASS: (.+)$", log, re.MULTILINE))
    for line in log.splitlines():
        if "UPDATE_RETENTION_" in line:
            print(line)
    require(rc == 0 and passed == CASES[case], f"{case}: failed (rc={rc}, see {output.name}/run.log)")


if __name__ == "__main__":
    src, out, environment = parse_guest_args(__doc__)
    failures = []
    for scenario in CASES:
        scenario_output = out / scenario
        scenario_output.mkdir()
        with tempfile.TemporaryDirectory(prefix="retention-") as sandbox:
            try:
                check(src, Path(sandbox), scenario_output, environment, scenario)
            except AssertionError as exc:
                failures.append(str(exc))
    require(not failures, "\n".join(failures))
