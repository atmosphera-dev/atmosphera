#!/usr/bin/env python3
"""Paired native refusal and recovery evidence in the plugin-overlay VM."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

from plugin_core_probe import FIXTURES, manifest, parse_guest_args, put_json, require
from plugin_native_load_probe import observe, prepare_profile


CASES = ("startup", "enable", "panel-settings", "rollback", "working-copy", "superseded", "check-error", "packaged",
         "retained-settings", "warn")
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
    with observe(source, work, output, session, installed_ui=True, retired_route_mode="enforce") as probe:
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


def warning_load(source, work, output, session):
    config = prepare_profile(work, {TARGET: {"enabled": True}})
    bad = payload(config / "plugins" / TARGET / "1.0.0", TARGET, "1.0.0", "legacy", legacy=True)
    shutil.copyfile(bad / "Legacy.qml", bad / "Second.qml")
    install(config, TARGET, "1.0.0")
    with observe(source, work, output, session, installed_ui=True, retired_route_mode="warn") as probe:
        row = recovered(probe, TARGET, "legacy", bad)
        require(row["main"] and not row["installedText"], row)
        put_json(output / "serving.json", row)
    lines = (output / "shell.log").read_text().splitlines()
    selector = f"local:{TARGET}: "
    warnings = [f"{file}:5: retired plugin route qs.Commons.AtmoColor; use pluginApi.theme"
                for file in ("Legacy.qml", "Second.qml")]
    sentinel = next(i for i, line in enumerate(lines) if "M7B_SENTINEL legacy" in line)
    require([line.split(selector, 1)[1] for line in lines[:sentinel]
             if line.lstrip().startswith("WARN") and selector in line and "retired plugin route" in line] == warnings,
            "Expected ordered source warnings before Main completed; see shell.log")
    return 0


def settings_fixture(path, file, label):
    manifest_path = path / "manifest.json"
    spec = json.loads(manifest_path.read_text())
    spec["entryPoints"]["settings"] = file
    put_json(manifest_path, spec)
    (path / file).write_text(f'''import QtQuick
Item {{
  required property var pluginApi
  objectName: "{label}:" + pluginApi.manifest.version
  readonly property bool settingsDirty: false
  implicitHeight: 32
}}
''')


def retained_settings(source, work, output, session):
    config = prepare_profile(work, {key: {"enabled": True} for key in (TARGET, OWNER)})
    target = config / "plugins" / TARGET
    settings_fixture(payload(target / "1.0.0", TARGET, "1.0.0", "start"), "Settings.qml", "installed-start")
    settings_fixture(payload(target / "2.0.0", TARGET, "2.0.0", "new"), "Other.qml", "installed-new")
    copy = payload(work / "working", TARGET, "1.0.0", "working")
    settings_fixture(copy, "Settings.qml", "working-page")
    payload(config / "plugins" / OWNER / "1.0.0", OWNER, "1.0.0", "owner")
    install(config, TARGET, "1.0.0", "2.0.0")
    install(config, OWNER, "1.0.0")
    with observe(source, work, output, session, installed_ui=True, retired_route_mode="enforce") as probe:
        require(probe.ipc("selectWorkingCopy", TARGET, str(copy), OWNER) == "true", "copy not requested")
        completion = probe.wait("result", lambda row: row is not None)
        require(completion["ok"], completion)
        require(probe.ipc("claimReplacement", TARGET, OWNER) == "true", "interceptor not installed")
        require(probe.ipc("rollback", TARGET) == "true", "activation not requested")
        retained = probe.wait("read", lambda row: row["version"] == "2.0.0" and row["canPresent"], TARGET)
        put_json(output / "retained.json", retained)
        require(retained["runtimeVersion"] == "1.0.0" and retained["sentinel"] == "working" and
                retained["directory"].rstrip("/") == str(copy) and retained["signals"] == 2, retained)
        for caller in ("stale", "installed", "runtime"):
            opened = probe.ipc("openSettings", TARGET, caller) == "true"
            row = probe.wait("readSettings", lambda row: row["visible"] or row["error"])
            put_json(output / f"settings-{caller}.json", dict(opened=opened, **row))
            if caller == "stale":
                require(not opened and not row["visible"] and row["error"] == "settings-runtime-owner", row)
                continue
            require(opened and row == dict(visible=True, label="working-page:1.0.0", error=""),
                    f"{caller} did not open retained settings: {row}")
            require(probe.ipc("closeSettings") == "true", "clean settings refused close")
            probe.wait("readSettings", lambda row: not row["visible"] and not row["label"])
        new_copy = payload(work / "next-working", TARGET, "2.0.0", "through-alias")
        settings_fixture(new_copy, "Other.qml", "aliased-page")
        alias = work / "alias"
        alias.symlink_to(new_copy, target_is_directory=True)
        require(probe.ipc("selectWorkingCopy", TARGET, str(alias), OWNER) == "true", "aliased copy not requested")
        completion = probe.wait("result", lambda row: row is not None)
        require(completion["ok"], completion)
        put_json(output / "aliased-root.json", recovered(probe, TARGET, "through-alias", alias))
    return 0


def main():
    source, output, session, args = parse_guest_args(__doc__, arguments={
        "--case": {"required": True, "choices": CASES}})
    with tempfile.TemporaryDirectory(prefix="m7b-", dir=os.environ["TMPDIR"]) as scratch:
        if args.case == "retained-settings":
            rc = retained_settings(source, Path(scratch), output, session)
        elif args.case == "warn":
            rc = warning_load(source, Path(scratch), output, session)
        else:
            require(args.case in ("startup", "enable", "check-error", "packaged"), "case not implemented")
            rc = startup(source, Path(scratch), output, session, args.case)
    verdict = ("M7B_EXPECTED_RED legacy revision loaded and ran its sentinel" if rc else
               f"M7B_LOAD_CHECK_PASS {args.case}")
    (output / "verdict.txt").write_text(verdict + "\n")
    print(verdict)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
