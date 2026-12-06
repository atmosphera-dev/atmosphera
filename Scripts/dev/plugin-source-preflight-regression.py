#!/usr/bin/env python3
"""Paired native refusal and recovery evidence in the plugin-overlay VM."""
import hashlib
import os
from pathlib import Path
import shutil
import tempfile

from plugin_core_probe import FIXTURES, manifest, parse_guest_args, put_json, require
from plugin_native_load_probe import observe, prepare_profile


CASES = ("startup", "enable", "panel-settings", "rollback", "working-copy", "superseded", "check-error", "packaged")
TARGET = "fixture-retired"
OWNER = "fixture-clean"


def payload(path, plugin_id, version, label, legacy=False):
    manifest(path, plugin_id, version)
    (path / "Main.qml").write_text(f'''import QtQuick
Item {{
  required property var pluginApi
  readonly property string sentinel: "{label}"
  Component.onCompleted: console.info("M7B_SENTINEL {label}")
}}
''')
    if legacy:
        shutil.copyfile(FIXTURES / "plugin-source-policy/retired/fixture-retired/Legacy.qml", path / "Legacy.qml")
    return path


def install(config, key, active, previous=None):
    put_json(config / "plugins" / key / ".versions.json", {"active": active, "previous": previous})


def digests(paths):
    return {str(file): hashlib.sha256(file.read_bytes()).hexdigest()
            for path in paths for file in sorted(path.rglob("*")) if file.is_file()}


def refusal(probe, key, selected="1.0.0", *, check_error=False):
    row = probe.wait("read", lambda state: bool(state["installedText"]) or state["serving"], key)
    if row["serving"] and row["sentinel"] == "legacy":
        return None
    require(row["version"] == selected, row)
    require(row["error"]["entryPoint"] == "sourcePolicy", row)
    require(not any(row[field] for field in ("serving", "api", "owner", "main", "bar", "desktop", "controlCenter",
                                             "provider", "lock", "signals", "sentinel")), row)
    text = row["installedText"]
    require(text == row["error"]["error"], row)
    selector = key if ":" in key else f"local:{key}"
    if check_error:
        require(selector in text and "plugin source check failed" in text and "retry" in text.lower(), row)
    else:
        for part in (selector, "Legacy.qml:5", "retired plugin route qs.Commons.AtmoColor", "pluginApi.theme"):
            require(part in text, row)
    return row


def recovered(probe, key, label, directory):
    row = probe.wait("read", lambda state: state["serving"] and state["sentinel"] == label, key)
    require(row["enabled"] and row["directory"].rstrip("/") == str(directory) and not row["error"], row)
    return row


def startup(source, work, output, session, case):
    config = prepare_profile(work, {TARGET: {"enabled": case != "enable"}, OWNER: {"enabled": True}})
    target = config / "plugins" / TARGET
    clean = payload(config / "plugins" / OWNER / "1.0.0", OWNER, "1.0.0", "clean")
    good = payload(target / "2.0.0", TARGET, "2.0.0", "repaired")
    bad = payload(target / "1.0.0", TARGET, "1.0.0", "legacy", legacy=True)
    if case == "check-error":
        (bad / "Decode.qml").write_bytes(b"\xff")
    install(config, TARGET, "1.0.0", "2.0.0")
    install(config, OWNER, "1.0.0")
    hashes = digests((clean, good, bad))
    put_json(output / "fixture-hashes.json", hashes)
    with observe(source, work, output, session, installed_ui=True) as probe:
        put_json(output / "clean.json", recovered(probe, OWNER, "clean", clean))
        if case == "enable":
            require(probe.ipc("enable", TARGET) == "true", "enable was not accepted")
        row = refusal(probe, TARGET, check_error=case == "check-error")
        if row is not None:
            put_json(output / "refusal.json", row)
            require(probe.ipc("rollback", TARGET) == "true", "rollback was not accepted")
            put_json(output / "recovered.json", recovered(probe, TARGET, "repaired", good))
    require(digests((clean, good, bad)) == hashes, "plugin source changed during load")
    text = (output / "shell.log").read_text()
    if row is None:
        require("M7B_SENTINEL legacy" in text, "pre-gate fixture did not create its sibling")
        return 1
    require("M7B_SENTINEL legacy" not in text, "refused revision instantiated its sibling")
    require(f"Plugin load error [{TARGET}/sourcePolicy]" in text and row["installedText"] in text, "no matching log")
    return 0


def main():
    source, output, session, args = parse_guest_args(__doc__, arguments={
        "--case": {"required": True, "choices": CASES}})
    with tempfile.TemporaryDirectory(prefix="m7b-", dir=os.environ["TMPDIR"]) as scratch:
        require(args.case in ("startup", "enable", "check-error", "packaged"), "case not implemented")
        rc = startup(source, Path(scratch), output, session, args.case)
    verdict = ("M7B_EXPECTED_RED legacy revision loaded and ran its sentinel" if rc else
               f"M7B_LOAD_CHECK_PASS {args.case}")
    (output / "verdict.txt").write_text(verdict + "\n")
    print(verdict)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
