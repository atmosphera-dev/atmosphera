#!/usr/bin/env python3
"""Verify monitor inheritance, retained raw rows, and metadata batch ownership."""
import argparse
import copy
import json
import os
from pathlib import Path
import re
import shutil

from fixtures.event_session import private_session
from fixture_profile import without_shell_overrides
from presentation_harness import check_execution_paths, run_harness


CASES = ("remove", "reorder", "move", "insert", "field", "existing", "duplicate", "disabled", "stale")
REFUSALS = ("disabled", "stale")
WIDE = 18446744073709551615


def raw_widgets():
    return {
        "left": [
            {"id": "FixtureHidden", "opaque": {"hidden": True}, "wide": WIDE},
            {"id": "Volume"},
            {"id": "Spacer", "opaque": {"spacer": True}, "wide": WIDE,
             "instanceSettings": {"keep": True}},
        ],
        "center": [],
        "right": [
            {"id": "Volume", "opaque": {"keep": True}, "wide": WIDE,
             "instanceSettings": {"keep": True}, "__proto__": {"original": True},
             "constructor": {"original": True}, "prototype": {"original": True}},
        ],
    }


def seed_case(config, screen, case):
    widgets = raw_widgets()
    bar = {"widgets": widgets, "screenOverrides": []}
    if case in ("existing", "disabled"):
        bar["screenOverrides"] = [
            {"name": screen, "enabled": case != "disabled", "opaque": "first", "widgets": widgets},
        ]
    elif case == "duplicate":
        bar["screenOverrides"] = [
            {"name": screen, "enabled": True, "opaque": "first"},
            {"name": screen, "opaque": "later-duplicate", "widgets": {
                "left": [{"id": "Volume", "middleClickCommand": "duplicate-command",
                          "opaque": {"duplicate": True}, "wide": WIDE}],
                "center": [], "right": [],
            }},
        ]
    (config / "settings").mkdir(parents=True)
    (config / "settings/bar.json").write_text(json.dumps(bar) + "\n")
    (config / "settings.json").write_text('{"settingsVersion":67,"opaque":18446744073709551615}\n')
    return bar


def expected_bar(initial, screen, case):
    expected = copy.deepcopy(initial)
    if case in REFUSALS:
        return expected
    rows = raw_widgets()
    if case == "remove":
        rows["left"].pop(2)
    elif case == "reorder":
        rows["left"].insert(1, rows["left"].pop(2))
    elif case == "move":
        rows["center"].append(rows["left"].pop(2))
    elif case == "insert":
        rows["right"].append({"id": "Spacer", "width": 20})
    else:
        rows["left"][1]["middleClickCommand"] = "fixture-command"
    if not expected["screenOverrides"]:
        expected["screenOverrides"].append({"name": screen})
    expected["screenOverrides"][0]["widgets"] = rows
    return expected


def isolated_environment(directory, socket):
    env = dict(without_shell_overrides(), QT_QPA_PLATFORM="wayland", WAYLAND_DISPLAY=str(socket),
               QT_QUICK_BACKEND="software", QML_DISABLE_DISK_CACHE="1",
               DBUS_SYSTEM_BUS_ADDRESS="unix:path=" + str(directory / "unused-system-bus"))
    for key in ("NIRI_SOCKET", "DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE", "SWAYSOCK"):
        env.pop(key, None)
    for key, leaf in (
        ("HOME", "home"), ("XDG_CONFIG_HOME", "config"), ("XDG_CACHE_HOME", "cache"),
        ("XDG_DATA_HOME", "data"), ("XDG_STATE_HOME", "state"), ("XDG_RUNTIME_DIR", "runtime"),
    ):
        path = directory / leaf
        path.mkdir(parents=True, mode=0o700)
        env[key] = str(path)
    for selector, leaf in (("CONFIG", "config"), ("CACHE", "cache"), ("STATE", "state")):
        env[f"ATMOSPHERA_{selector}_DIR"] = str(directory / leaf / "atmosphera")
    return env


def run_fixture(fixture, env, work, mode, marker, case=""):
    work.mkdir()
    env = dict(env, BAR_PROJECTION_MODE=mode, BAR_PROJECTION_CASE=case)
    command = private_session(Path(env["XDG_RUNTIME_DIR"]), ["qs", "-p", fixture, "--no-color"])
    execution = run_harness(command, work, env, 60)
    log = (work / "shell.log").read_text(errors="replace")
    assert execution["exit_code"] == 0 and execution["cleanup_complete"], (work.name, log, execution)
    assert marker in log, (work.name, log)
    for error in ("BAR_PROJECTION_ASSERT:", "ReferenceError:", "SyntaxError:"):
        assert error not in log, (work.name, log)
    # Both trees emit these delegate lookup warnings during initial construction.
    known = r"@(Widgets/NSectionEditor|Services/UI/BarWidgetRegistry)\.qml.*TypeError: Cannot (read property|call method) 'startsWith' of undefined"
    unexpected = [line for line in log.splitlines() if "TypeError:" in line and not re.search(known, line)]
    assert not unexpected, (work.name, unexpected)
    return log


def exercise_case(fixture, work, display, screen, case):
    directory = work / case
    env = isolated_environment(directory, display)
    config = Path(env["ATMOSPHERA_CONFIG_DIR"])
    initial = seed_case(config, screen, case)
    legacy = (config / "settings.json").read_bytes()
    expected = expected_bar(initial, screen, case)
    save_marker = "REFUSED_PASS" if case in REFUSALS else "SAVED_PASS"
    for mode, marker in (("edit", save_marker), ("restart", "RESTART_PASS")):
        run_fixture(fixture, env, directory / mode, mode, "BAR_PROJECTION: " + marker, case)
        actual = json.loads((config / "settings/bar.json").read_text())
        assert actual == expected, (case, mode, actual, expected)
        assert (config / "settings.json").read_bytes() == legacy, (case, mode, "legacy source changed")
    print(f"PASS {case}: bar consumer, raw persistence, and cold restart")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--case", choices=("all", "batches", *CASES), default="all")
    args = parser.parse_args()
    source, work = args.source.resolve(), args.workspace.resolve()
    check_execution_paths(parser, work, source=source)
    display = Path(os.environ["XDG_RUNTIME_DIR"]) / os.environ["WAYLAND_DISPLAY"]
    assert display.is_socket(), "guest Wayland session required"
    work.mkdir()
    shell = work / "shell"
    shutil.copytree(source, shell, ignore=shutil.ignore_patterns(".git", ".envrc", "__pycache__", "*.bak"))
    fixture = shell / "bar-projection-inheritance.qml"
    shutil.copyfile(source / "Scripts/dev/fixtures" / fixture.name, fixture)
    discovery = isolated_environment(work / "discovery", display)
    log = run_fixture(fixture, discovery, work / "discover", "discover", "BAR_PROJECTION_SCREEN:")
    screen = json.loads(re.search(r"BAR_PROJECTION_SCREEN: (\"[^\n]*\")", log)[1])
    if args.case in ("all", "batches"):
        run_fixture(fixture, discovery, work / "batches", "batches", "BAR_PROJECTION: BATCH_PASS")
        print("PASS batch receipts: ready, failed, replaced, and late")
    if args.case != "batches":
        cases = CASES if args.case == "all" else (args.case,)
        for case in cases:
            exercise_case(fixture, work, display, screen, case)


if __name__ == "__main__":
    main()
