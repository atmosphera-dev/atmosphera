#!/usr/bin/env python3
"""Prove a redundant registry save cannot stall a later write or reload."""

import json
import tempfile
from pathlib import Path

from plugin_core_probe import manifest, parse_guest_args, put_json, require, run_probe


if __name__ == "__main__":
    source, output, environment = parse_guest_args(__doc__)
    with tempfile.TemporaryDirectory(prefix="registry-writer-") as sandbox:
        work = Path(sandbox)
        key = "registry-writer-probe"
        config = work / "config"
        plugin = config / "plugins" / key
        manifest(plugin / "1.0.0", key, "1.0.0")
        put_json(plugin / ".versions.json", {"active": "1.0.0", "previous": None})
        registry = config / "plugins.json"
        put_json(registry, {"version": 6, "states": {key: {"enabled": True, "sourceUrl": None}}, "sources": []})
        rc, log = run_probe(source, work, output, "plugin-registry-writer-probe.qml", environment)
        snapshot = registry.read_text()
        (output / "plugins-after.json").write_text(snapshot)
        enabled = json.loads(snapshot)["states"][key]["enabled"]
        for line in log.splitlines():
            if "REGISTRY_WRITER_" in line:
                print(line)
        print(f"registry on disk after exit: enabled={enabled}")
        require(rc == 0 and "REGISTRY_WRITER_PASS:" in log and enabled is True,
                f"registry mutation/reload did not complete (rc={rc}, see {output}/run.log)")
