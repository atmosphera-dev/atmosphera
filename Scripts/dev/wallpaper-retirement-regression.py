#!/usr/bin/env python3
"""Exercise retirement across two clean shell boots of the same private profile (VM only)."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from fixture_profile import without_shell_overrides
from workspace_guard import require_disk_backed_paths


IDS = {"parallax-wallpaper", "wallpaper-carousel", "wallcards"}
CONTROL = "mw-control"
MANAGER = "plugin-manager"
LEGACY = {"parallax-wallpaper": {"parallaxDirection": "vertical", "vParallaxAmount": 19,
                                "vParallaxDuration": 372, "hParallaxAmount": 87},
          "wallpaper-carousel": {"itemWidth": 373, "wallpaperDirectory": "/should-not-import"},
          "wallcards": {"keepMe": True}}
VERSION = "1.0.0"
FIXTURE = Path(__file__).resolve().parent / "fixtures/wallpaper-retirement.qml"


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value) + "\n")


def seed(config, interrupted=False, manager=None):
    states = {}
    for key in sorted(IDS | {CONTROL}):
        directory = config / "plugins" / key
        settings = LEGACY.get(key, {})
        fields = {name: {"type": {str: "String", int: "Real", bool: "Boolean"}[type(value)]}
                  for name, value in settings.items()}
        metadata = dict(defaultSettings=settings, settingsSchema=dict(version=1, fields=fields))
        write_json(directory / "manifest.json", dict(id=key, name=key, version=VERSION, author="MW",
                                                     description="Regression fixture", entryPoints={"main": "Main.qml"},
                                                     metadata=metadata))
        (directory / "Main.qml").write_text('import QtQuick\n\nItem {\n  property var pluginApi\n}\n')
        states[key] = dict(enabled=True, sourceUrl=None)
    if manager is not None:
        version = json.loads((manager / "manifest.json").read_text())["version"]
        assert version == "1.0.12", "expected the last catalog Plugin Manager payload"
        shutil.copytree(manager, config / "plugins" / MANAGER / version)
        write_json(config / "plugins" / MANAGER / ".versions.json", dict(active=version, previous=None))
        (config / "plugins" / MANAGER / "data").mkdir()
        (config / "plugins" / MANAGER / "data" / "preserved.txt").write_text("keep\n")
        states[MANAGER] = dict(enabled=True, sourceUrl=None)
        write_json(config / "settings/plugins" / (MANAGER + ".json"), {"iconColor": "primary"})
    if interrupted:
        # Retirement already persisted the disabled state but settings did not
        # settle. A newly discovered local plugin still needs v2 normalization.
        states["parallax-wallpaper"].update(enabled=False, wallpaperRetirementWasEnabled=True)
        del states[CONTROL]["sourceUrl"]
    write_json(config / "plugins.json", dict(version=6, states=states, sources=[]))
    for key, value in LEGACY.items():
        # Cover the user-owned location and the legacy fallback; leave evidence
        # for even the no-replacement retirement.
        path = (config / "plugins" / key / "settings.json" if key == "wallpaper-carousel"
                else config / "settings/plugins" / (key + ".json"))
        write_json(path, value)


def boot(source, output, env, name):
    log = output / (name + ".log")
    with tempfile.NamedTemporaryFile(mode="wb", suffix=".qml", prefix="mw-retirement-", dir=source) as entry:
        entry.write(FIXTURE.read_bytes())
        entry.flush()
        with log.open("w") as stream:
            try:
                result = subprocess.run(["qs", "-p", entry.name, "--no-color"], env=env, cwd=source,
                                        stdout=stream, stderr=subprocess.STDOUT, timeout=60)
            except subprocess.TimeoutExpired as error:
                raise RuntimeError(f"{name}: shell timed out; see {log}") from error
    records = [line.split("MW_RETIREMENT|", 1)[1] for line in log.read_text().splitlines() if "MW_RETIREMENT|" in line]
    if result.returncode or len(records) != 1:
        raise RuntimeError(f"{name}: no valid shell observation; see {log}")
    record = json.loads(records[0])
    write_json(output / (name + ".json"), record)
    return record


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, required=True, help="disposable shell source")
    cli.add_argument("--output", type=Path, required=True, help="new disk-backed profile and evidence dir")
    cli.add_argument("--interrupted", action="store_true", help="restore after persisted disable but before migrated settings")
    cli.add_argument("--manager", type=Path, help="include the unmodified Plugin Manager 1.0.12 payload")
    args = cli.parse_args()
    source, output = args.source.resolve(), args.output.resolve()
    require_disk_backed_paths(source, output.parent, os.environ["TMPDIR"])
    output.mkdir()
    dirs = {name: output / name for name in ("config", "cache", "state", "data", "tmp")}
    for path in dirs.values():
        path.mkdir()
    config = dirs["config"]
    seed(config, interrupted=args.interrupted, manager=args.manager)
    settings = json.loads((source / "Configs/defaults.json").read_text())
    settings["settingsVersion"] = 63
    settings["general"]["showChangelogOnStartup"] = False
    write_json(config / "settings.json", settings)
    env = dict(without_shell_overrides(), LC_ALL="C.UTF-8", TMPDIR=str(dirs["tmp"]),
               ATMOSPHERA_SETTINGS_FILE=str(config / "settings.json"))
    for name in ("config", "cache", "state", "data"):
        env[f"XDG_{name.upper()}_HOME"] = str(dirs[name])
        env[f"ATMOSPHERA_{name.upper()}_DIR"] = str(dirs[name])
    if args.manager:
        env["ATMOSPHERA_RETIREMENT_TEST_MANAGER"] = "1"

    package_files = {path: path.read_bytes() for path in (config / "plugins").glob("*/*") if path.is_file() and path.parent.name != MANAGER}
    user_settings = {path: path.read_bytes() for path in (config / "settings/plugins").glob("*.json")}
    manager_files = {path: path.read_bytes() for path in (config / "plugins" / MANAGER).rglob("*") if path.is_file()}
    failures = []

    def check(condition, label):
        print(f"{'PASS' if condition else 'FAIL'} {label}")
        if not condition:
            failures.append(label)

    first = boot(source, output, env, "first")
    retired_ids = IDS | ({MANAGER} if args.manager else set())
    check(set(first["installed"]) == retired_ids | {CONTROL} and not first["errors"] and CONTROL in first["loaded"],
          "all fixture packages discovered; nonretired control really loaded")
    states = json.loads((config / "plugins.json").read_text())["states"]
    for key in sorted(retired_ids):
        check(key not in first["loadedAtStartup"], f"{key}: not loaded at startup")
        check(first["explicitLoads"].get(key) == [dict(status="failed", code="plugin-load-cancelled")]
              and key not in first["loaded"], f"{key}: explicit load refused once and not loaded")
        check(key not in first["enabled"] and states.get(key, {}).get("enabled") is False, f"{key}: durably disabled")
        check(key not in first["browser"] and CONTROL in first["browser"], f"{key}: browser hides only retired rows")
    check(set(first.get("receipt", [])) == retired_ids and len(first.get("receipt", [])) == len(retired_ids), "one receipt per ID")
    check(first["parallax"] == dict(enabled=True, amount=19, duration=372), "vertical Parallax tuning migrated")
    check(first["carousel"] == dict(itemWidth=373), "Carousel tuning migrated without directory")
    notices = first["notices"]
    check(len(notices) == 1 and notices[0]["type"] == "notice" and notices[0]["actionable"]
          and bool(notices[0]["actionLabel"]) and len(notices[0]["description"].splitlines()) == len(retired_ids),
          "one actionable notice covering all retired IDs")
    if args.manager:
        manager_notices = first["managerNotices"]
        check(len(manager_notices) == 1 and manager_notices[0]["type"] == "notice"
              and manager_notices[0]["actionable"] and "Settings -> Plugins -> Available" in manager_notices[0]["description"],
              "Plugin Manager: one actionable notice names the built-in Available tab")

    # Edit the destination while leaving the legacy inputs untouched. A second
    # migration would clobber the edit even if it happened to suppress its toast.
    override = config / "settings/wallpaper.json"
    saved = json.loads(override.read_text()) if override.exists() else None
    check(saved and set(saved.get("retiredPlugins", [])) == retired_ids and saved["parallax"]["amount"] == 19
          and saved["carousel"]["itemWidth"] == 373, "receipt and migrated tuning saved together on disk")
    if override.exists():
        saved["parallax"]["amount"] = 31
        saved["carousel"]["itemWidth"] = 444
        write_json(override, saved)
    second = boot(source, output, env, "restart")
    check(set(second.get("receipt", [])) == retired_ids and second["notices"] == [] and
          second["parallax"] == dict(enabled=True, amount=31, duration=372) and second["carousel"] == dict(itemWidth=444),
          "restart retains receipts and user edits without migrating or notifying again")
    if args.manager:
        check(second["managerNotices"] == [] and MANAGER not in second["loadedAtStartup"],
              "Plugin Manager: restart stays disabled and does not notify twice")
        check(all(path.is_file() and path.read_bytes() == data for path, data in manager_files.items()),
              "Plugin Manager: exact versioned payload retained byte-for-byte")
    for path, data in package_files.items():
        # The install store versions legacy code but leaves legacy preferences at the root.
        current = path if path.name == "settings.json" else path.parent / VERSION / path.name
        check(current.is_file() and current.read_bytes() == data, f"{path.parent.name}/{path.name}: bytes retained")
    check(all(path.is_file() and path.read_bytes() == data for path, data in user_settings.items()),
          "user-owned legacy settings retained byte-for-byte")
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
