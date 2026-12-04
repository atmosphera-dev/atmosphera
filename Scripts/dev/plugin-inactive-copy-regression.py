#!/usr/bin/env python3
"""Prove dormant working-copy admission and normal enable in the overlay guest."""

import json
import re
import tempfile
from pathlib import Path

from plugin_core_probe import manifest, parse_guest_args, put_json, require, run_probe


OWNER = "inactive-owner"
TARGET = "inactive-target"
FOREIGN = "inactive-foreign"


def fixture(config):
    def payload(path, key, label):
        manifest(path, key, "1.0.0")
        (path / "Main.qml").write_text(
            "import QtQuick\nItem { required property var pluginApi; readonly property string value: "
            + json.dumps(label) + " }\n", encoding="utf-8"
        )

    installs = config / "plugins"
    for key in (OWNER, TARGET, FOREIGN):
        payload(installs / key / "1.0.0", key, "installed")
        put_json(installs / key / ".versions.json", {"active": "1.0.0", "previous": None})
    data = installs / OWNER / "data"
    for label in ("edited", "update", "revert"):
        payload(data / label, TARGET, label)
    payload(data / "invalid", FOREIGN, "invalid")
    put_json(config / "plugins.json", {"version": 6, "sources": [], "states": {
        key: {"enabled": key != TARGET, "sourceUrl": None} for key in (OWNER, TARGET, FOREIGN)
    }})
    settings = config / "settings"
    settings.mkdir()
    put_json(settings / "bar.json", {"widgets": {"left": [], "center": [], "right": []}})


def run(source, output, environment, phase, expect, persisted=None):
    receipt = output / phase
    receipt.mkdir()
    with tempfile.TemporaryDirectory(prefix="ic-") as sandbox:
        work = Path(sandbox)
        config = persisted if persisted is not None else work / "config"
        if persisted is None:
            fixture(config)
        rc, log = run_probe(source, work, receipt, "plugin-inactive-copy-probe.qml", {
            **environment, "M9_PHASE": phase, "M9_EXPECT": expect,
        }, config=config)
        for line in re.findall(r"INACTIVE_COPY_(?:PASS|FAIL|RED): .+$", log, re.MULTILINE):
            print(line)
        if expect == "red":
            require(rc == 0 and "INACTIVE_COPY_PASS: ready" in log and
                    "INACTIVE_COPY_RED: owned apply refused while disabled" in log,
                    f"red must reach the owned dormant-Apply assertion (rc={rc}, see {receipt}/run.log)")
        else:
            require(rc == 0 and f"INACTIVE_COPY_PASS: {phase}\n" in log,
                    f"{phase} failed (rc={rc}, see {receipt}/run.log)")
        data = config / "plugins" / OWNER / "data"
        if phase == "record":
            record = re.search(r"INACTIVE_COPY_RECORD: (.+)$", log, re.MULTILINE)
            require(record is not None, "owner received no selection receipt to persist")
            put_json(data / "receipt.json", json.loads(record[1]))
        if phase == "restore":
            require(not data.exists(), "owner removal kept its data and receipt")
        print(f"JOINED {phase}")


def main():
    source, output, environment, args = parse_guest_args(__doc__, arguments={
        "--case": {"choices": ("units", "inactive", "units,inactive"), "required": True},
        "--expect": {"choices": ("green", "red"), "required": True},
    })
    require(args.expect == "green" or args.case == "inactive", "red requires --case inactive")
    if "units" in args.case.split(","):
        run(source, output, environment, "units", args.expect)
        print("PASS units")
    if "inactive" in args.case.split(","):
        run(source, output, environment, "inactive", args.expect)
        if args.expect == "green":
            with tempfile.TemporaryDirectory(prefix="ic-state-") as state:
                config = Path(state) / "config"
                fixture(config)
                run(source, output, environment, "record", "green", config)
                run(source, output, environment, "restore", "green", config)
        print(f"PASS inactive ({args.expect})")


if __name__ == "__main__":
    main()
