#!/usr/bin/env python3
"""Observe typed failures, one report, real Installed rows and mixed batches in a VM."""
import hashlib
import json
from pathlib import Path
import re
import tempfile

from plugin_core_probe import manifest, parse_guest_args, put_json, require, run_probe


WORKER = '''
import json
import os
from pathlib import Path
import subprocess
import sys

action = sys.argv[1]
target = sys.argv[3] if len(sys.argv) > 3 else ""
if ((action == "stage" and target.endswith((":fail-target", ":install-target")))
        or (action in ("remove", "rollback") and target.endswith(":fail-target"))):
    code, phase = ("source-stalled", "acquire") if action == "stage" else ("filesystem", action)
    print(json.dumps({"v": 1, "ok": False, "code": code, "phase": phase,
                      "detail": "diagnostic-sentinel https://alice:private-credential@example.invalid/repo?token=private-query"}))
    sys.exit(1)
result = subprocess.run([sys.executable, os.environ["REPORTING_STORE"], *sys.argv[1:]])
sys.exit(result.returncode)
'''


def check(source, work, output, env, language):
    config, catalog = work / "config", work / "catalog"
    url = catalog.as_uri()
    prefix = hashlib.sha256(url.encode()).hexdigest()[:6] + ":"
    plugins = []
    for plugin in ("fail-target", "good-target", "install-target"):
        manifest(catalog / plugin, plugin, "1.1.0")
        plugins.append(json.loads((catalog / plugin / "manifest.json").read_text()))
        if plugin == "install-target":
            continue
        folder = config / "plugins" / (prefix + plugin)
        manifest(folder / "1.0.0", plugin, "1.0.0")
        manifest(folder / "0.9.0", plugin, "0.9.0")
        put_json(folder / ".versions.json", {"active": "1.0.0", "previous": "0.9.0"})
    put_json(catalog / "registry.json", {"plugins": plugins})
    put_json(config / "plugins.json", {"version": 6, "sources": [{"name": "Fixture", "url": url, "enabled": True}],
             "states": {prefix + plugin: {"enabled": True, "sourceUrl": url} for plugin in ("fail-target", "good-target")}})
    (config / "settings").mkdir()
    put_json(config / "settings" / "general.json", {"language": language})
    store = work / "store.py"
    store.write_bytes((source / "Scripts/python/plugin-install-store.py").read_bytes())
    wrapper = work / "worker.py"
    wrapper.write_text(WORKER)
    rc, log = run_probe(source, work, output, "plugin-store-reporting.qml",
                        dict(env, REPORTING_STORE=str(store), REPORTING_PREFIX=prefix, REPORTING_LANGUAGE=language),
                        {"Scripts/python/plugin-install-store.py": wrapper})
    require(rc == 0 and "PLUGIN_REPORTING_PASS" in log, "native reporting failed; see run.log")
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
    require(not re.search("private-credential|private-query|alice", log), "report leaked credentials")
    require("Plugin load error" not in log and "Invalid write to global" not in log, "operation misreported as runtime error")
    print(f"PASS ({language}): row/toast/callback/signal/IPC isolation, correlated logs and mixed Update All counts")


if __name__ == "__main__":
    source, output, environment = parse_guest_args(__doc__, loader_workspace=True)
    for language in ("en", "de"):
        locale_output = output / language
        locale_output.mkdir()
        # Quickshell appends its instance path to the private runtime socket path.
        with tempfile.TemporaryDirectory(prefix="p-") as temporary:
            check(source, Path(temporary), locale_output, environment, language)
