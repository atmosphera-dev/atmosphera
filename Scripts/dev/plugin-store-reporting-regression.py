#!/usr/bin/env python3
"""Observe typed failures, one report, real Installed rows and mixed batches in a VM."""
import hashlib
import json
from pathlib import Path
import re
import tempfile

from plugin_core_probe import manifest, parse_guest_args, put_json, require, run_probe


PRIVATE_SOURCE = "https://fixture:source-auth-sentinel@example.invalid/team's-repo?access_token=source-query-sentinel"


WORKER = '''
import json
import os
from pathlib import Path
import subprocess
import sys

action = sys.argv[1]
target = sys.argv[3] if len(sys.argv) > 3 else ""
def failure(code, phase):
    return {"v": 1, "ok": False, "code": code, "phase": phase,
            "detail": 'diagnostic-sentinel https://alice:private-credential@example.invalid/repo?token="private-query with spaces"'}

command = [sys.executable, os.environ["REPORTING_STORE"]]
if action == "catalog-source" and target == os.environ["REPORTING_PRIVATE_SOURCE"]:
    result = failure("source-unreachable", "acquire")
    result["detail"] = "Git refused " + target
    print(json.dumps(result))
    sys.exit(1)
if action == "stage-source":
    selected = sys.argv[4:]
    real_keys = [key for key in selected if not key.endswith((":fail-target", ":install-target"))]
    rows = {}
    if real_keys:
        result = subprocess.run([*command, *sys.argv[1:4], *real_keys], capture_output=True, text=True)
        if result.returncode != 0:
            sys.stdout.write(result.stdout)
            sys.stderr.write(result.stderr)
            sys.exit(result.returncode)
        receipt = json.loads(result.stdout)
        rows = {row["key"]: row["outcome"] for row in receipt["value"]["rows"]}
    else:
        receipt = {"v": 1, "ok": True, "code": "ok", "phase": action, "detail": "",
                   "value": {"snapshot": json.loads(sys.argv[3])}}
    receipt["value"]["rows"] = [{"key": key, "outcome": rows.get(key) or failure("source-stalled", "acquire")}
                                 for key in selected]
    print(json.dumps(receipt))
    sys.exit(0)
if action in ("remove", "rollback") and target.endswith(":fail-target"):
    print(json.dumps(failure("filesystem", action)))
    sys.exit(1)
result = subprocess.run([*command, *sys.argv[1:]])
sys.exit(result.returncode)
'''


def check(source, work, output, env, language, mismatch=False):
    config, catalog = work / "config", work / "catalog"
    url = catalog.as_uri()
    prefix = hashlib.sha256(url.encode()).hexdigest()[:6] + ":"
    plugins = []
    for plugin in ("fail-target", "good-target", "install-target"):
        manifest(catalog / plugin, plugin, "1.1.0")
        plugins.append(json.loads((catalog / plugin / "manifest.json").read_text()))
        if mismatch and plugin == "good-target":
            # The catalog advertises 1.1.0, but the selected live source serves 1.0.0.
            put_json(catalog / plugin / "manifest.json", dict(plugins[-1], version="1.0.0"))
        if plugin == "install-target":
            continue
        folder = config / "plugins" / (prefix + plugin)
        manifest(folder / "1.0.0", plugin, "1.0.0")
        if plugin == "good-target":
            selection = folder / "1.0.0" / "manifest.json"
            payload = json.loads(selection.read_text())
            payload["entryPoints"]["icons"] = "icons.json"
            put_json(selection, payload)
            put_json(selection.with_name("icons.json"), {"icons": {}})
        manifest(folder / "0.9.0", plugin, "0.9.0")
        put_json(folder / ".versions.json", {"active": "1.0.0", "previous": "0.9.0"})
    put_json(catalog / "registry.json", {"plugins": plugins})
    put_json(config / "plugins.json", {"version": 6, "sources": [{"name": "Fixture", "url": url, "enabled": True},
             {"name": "Private source", "url": PRIVATE_SOURCE, "enabled": True}],
             "states": {prefix + plugin: {"enabled": True, "sourceUrl": url} for plugin in ("fail-target", "good-target")}})
    (config / "settings").mkdir()
    put_json(config / "settings" / "general.json", {"language": language})
    entry = "Scripts/python/plugin-install-store.py"
    wrapper = work / "worker.py"
    wrapper.write_text(WORKER)
    rc, log = run_probe(source, work, output, "plugin-store-reporting.qml",
                        dict(env, REPORTING_STORE=str(source / entry), REPORTING_PREFIX=prefix, REPORTING_LANGUAGE=language,
                             REPORTING_PRIVATE_SOURCE=PRIVATE_SOURCE, REPORTING_MISMATCH="1" if mismatch else ""),
                        {entry: wrapper})
    require(rc == 0 and "PLUGIN_REPORTING_PASS" in log, "native reporting failed; see run.log")
    if mismatch:
        selected = json.loads((config / "plugins" / (prefix + "good-target") / ".versions.json").read_text())
        require(selected["active"] == "1.0.0" and selected["previous"] == "0.9.0", "mismatch changed the installed selection")
        print(f"PASS ({language}): single and batch update refuse a mismatched version without retiring the runtime")
        return
    require(not re.search("source-(auth|query)-sentinel", log), "source URL leaked a credential")
    catalog_logs = [line for line in log.splitlines() if "PluginStore" in line and "operation=catalog " in line]
    require(all("plugin=source:" in line for line in catalog_logs) and
            any("code=source-unreachable" in line and "example.invalid/team's-repo?[redacted]" in line for line in catalog_logs),
            "catalog reporting did not use an opaque source ID and sanitized diagnostic")
    failures = [line for line in log.splitlines() if "PluginStore" in line and "operation=update " in line and "code=source-stalled" in line]
    starts = [line for line in log.splitlines() if "PluginStore" in line and "operation=update " in line and "phase=start" in line]
    terminals = [line for line in log.splitlines() if "PluginStore" in line and "operation=update " in line and " code=" in line]
    require(len(failures) == 2 and len(starts) == len(terminals) == 3, "wrong update start/terminal report counts")
    require(all("diagnostic-sentinel" in line for line in failures), "failure diagnostic missing from report")
    for operation, count in (("install", 2), ("remove", 1), ("rollback", 1)):
        related = [line for line in log.splitlines() if "PluginStore" in line and f"operation={operation} " in line]
        require(sum("phase=start" in line for line in related) == count
                and sum("diagnostic-sentinel" in line for line in related) == count,
                f"expected one start and one diagnostic per {operation}")
    require(not re.search("private-credential|private-query|with spaces|alice", log), "report leaked credentials")
    require("Plugin load error" not in log and "Invalid write to global" not in log, "operation misreported as runtime error")
    print(f"PASS ({language}): load/update overlap, row/toast/callback/signal/IPC isolation, correlated logs and mixed Update All counts")


if __name__ == "__main__":
    source, output, environment, args = parse_guest_args(__doc__, loader_workspace=True,
        arguments={"--update-mismatch": {"action": "store_true"}})
    for language in ("en", "de"):
        locale_output = output / language
        locale_output.mkdir()
        # Quickshell appends its instance path to the private runtime socket path.
        with tempfile.TemporaryDirectory(prefix="p-") as temporary:
            check(source, Path(temporary), locale_output, environment, language, args.update_mismatch)
