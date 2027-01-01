#!/usr/bin/env python3
"""Drive the real desktop surfaces in a disposable shell, VM only.

Each case runs the whole shell on the guest's Wayland session with a private bus
and profile, and compares what its surfaces show after each step.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil

from fixtures.event_session import private_session
from fixture_profile import without_shell_overrides
from presentation_harness import add_execution_arguments, check_execution_paths, run_harness, write_receipt
from qml_probe import inject_probe, probe_owner_path

FIXTURES = Path(__file__).resolve().parent / "fixtures/desktop-surfaces"
BROWSER = """[Desktop Entry]
Type=Application
Name=Zen Browser
Exec=true
StartupWMClass=zen
Actions=private;

[Desktop Action private]
Name=Private Window
Exec=true
"""
IMPORTS = {"import QtTest", "import Quickshell.Io"}


def replace_name(shell, files, old, new):
    """Give the copied consumers a controllable source for one native value."""
    for name in files:
        path = shell / name
        path.write_text(re.sub(rf"(?<![\w.]){re.escape(old)}\b", new, path.read_text()))


def prepare_dock(work, shell, env):
    entries = work / "data/applications"
    entries.mkdir()
    (entries / "zen-browser-bin.desktop").write_text(BROWSER)
    shutil.copyfile(FIXTURES / "FixtureToplevels.qml", shell / "Commons/FixtureToplevels.qml")
    names = [path.relative_to(shell) for folder in ("Modules/Dock", "Modules/Panels/Dock")
             for path in (shell / folder).glob("*.qml")]
    replace_name(shell, names, "ToplevelManager", "FixtureToplevels")
    controller = shell / "Modules/Dock/DockController.qml"
    controller.write_text(inject_probe(controller.read_text(), """
  readonly property var testStartTimers: startTimers
  readonly property var testMenu: menu
""", root_id="root"))
    session = probe_owner_path(shell)
    text = session.read_text()
    assert text.count("          Dock {}\n") == 1, "the session's own dock"
    session.write_text(text.replace("          Dock {}\n", ""))


def prepare_dock_items(work, shell, env):
    prepare_dock(work, shell, env)
    for name in ("One", "Two", "Three"):
        (work / f"data/applications/surface-{name.lower()}.desktop").write_text(
            f"[Desktop Entry]\nType=Application\nName=Surface {name}\nExec=true\n")


def prepare_nothing(work, shell, env):
    pass


def prepare_tray(work, shell, env):
    # The source under test can be a parent without this fixture.
    shutil.copyfile(FIXTURES / "tray-items.py", shell / "surface-tray-items.py")


def prepare_calendar(work, shell, env):
    shutil.copyfile(FIXTURES / "FixtureClock.qml", shell / "Commons/FixtureClock.qml")
    replace_name(shell, ["Modules/Cards/CalendarMonthCard.qml"], "Time.now", "FixtureClock.now")
    launches = work / "launches"
    launches.touch()
    program = work / "bin/gnome-calendar"
    program.parent.mkdir()
    program.write_text(f'#!/bin/sh\necho "$@" > "{launches}"\n')
    program.chmod(0o700)
    env.update(PATH=f"{program.parent}:{env['PATH']}", SURFACE_LAUNCHES=str(launches),
               TZ="America/Los_Angeles")


# The last lines are the defaults up to 0.15, which a profile that has them stored keeps.
DOCK = {"enabled": True, "dockType": "floating", "displayMode": "always_visible", "onlySameOutput": True,
        "pinnedApps": [],
        "showLauncherIcon": False, "launcherPosition": "end", "pinnedStatic": False, "inactiveIndicators": False,
        "groupApps": False, "groupIndicatorStyle": "dots", "deadOpacity": 0.6}
CASES = {
    "dock": dict(probe="dock.qml.in", prepare=prepare_dock,
                 imports={"import qs.Modules.Dock", "import qs.Modules.Panels.Settings.Tabs.Dock",
                          "import qs.Modules.Panels.SetupWizard"},
                 settings={"bar": {"position": "top"}, "dock": DOCK}),
    "dock-without-bar": dict(probe="dock-without-bar.qml.in", prepare=prepare_dock,
                             imports={"import qs.Modules.Dock"},
                             settings={"bar": {"position": "none"}, "dock": dict(DOCK, showLauncherIcon=True)}),
    # The settings page of the kept items, beside the dock that shows them
    "dock-items": dict(probe="dock-items.qml.in", prepare=prepare_dock_items,
                       imports={"import qs.Modules.Dock", "import qs.Modules.Panels.Settings.Tabs.Dock",
                                "import qs.Modules.Panels.Launcher.Providers",
                                "import QtQuick.Window", "import Quickshell.Wayland"},
                       settings={"bar": {"position": "top"}, "dock": dict(DOCK, pinnedStatic=True)}),
    # Nothing is stored yet: what a new user gets
    "dock-new-user": dict(probe="dock-new-user.qml.in", prepare=prepare_dock,
                          imports={"import qs.Modules.Dock"}, settings=None),
    "setup-welcome": dict(probe="setup-welcome.qml.in", prepare=prepare_nothing,
                          imports={"import qs.Modules.Panels.SetupWizard"}, settings=None),
    "about": dict(probe="about.qml.in", prepare=prepare_nothing,
                  imports={"import qs.Modules.Panels.Settings.Tabs.About"}, settings={"bar": {"position": "top"}}),
    "tray": dict(probe="tray.qml.in", prepare=prepare_tray,
                 imports={"import Quickshell.Services.SystemTray"},
                 settings={"bar": {"position": "top", "widgets": {"left": [], "center": [], "right": [
                     {"id": "Tray", "pinned": ["bar-*"], "blacklist": ["blocked*"], "hidePassive": True,
                      "drawerEnabled": True}]}}}),
    "taskbar": dict(probe="taskbar.qml.in", prepare=prepare_nothing,
                    imports={"import qs.Modules.Panels.Settings.Bar.WidgetSettings",
                             "import qs.Services.Compositor"},
                    settings={"bar": {"position": "top", "widgets": {
                        "left": [{"id": "Taskbar", "onlySameOutput": True, "onlyActiveWorkspaces": False,
                                  "showPinnedApps": False}],
                        "center": [{"id": "Workspace", "followFocusedScreen": False, "hideUnoccupied": False}],
                        "right": []}},
                        "dock": {"enabled": False, "pinnedApps": ["pinned"]}}),
    "calendar": dict(probe="calendar.qml.in", prepare=prepare_calendar,
                     imports={"import qs.Modules.Cards"},
                     settings={"location": {"firstDayOfWeek": 1, "showCalendarEvents": True,
                                            "use12hourFormat": False}}),
}


def run_case(name, source, work, budget):
    case = CASES[name]
    work.mkdir()
    for leaf in ("runtime", "home", "config", "cache", "data", "state"):
        (work / leaf).mkdir(mode=0o700)
    shell = work / "shell"
    shutil.copytree(source, shell, ignore=shutil.ignore_patterns(".git", ".envrc", "__pycache__"))
    sections = work / "config/atmosphera/settings"
    if case["settings"] is not None:
        sections.mkdir(parents=True)
        (sections.parent / "settings.json").write_text('{"settingsVersion":67}\n')
        for section, values in case["settings"].items():
            (sections / f"{section}.json").write_text(json.dumps(values))

    display = Path(os.environ["XDG_RUNTIME_DIR"]) / os.environ["WAYLAND_DISPLAY"]
    assert display.is_socket(), "guest Wayland session required"
    env = dict(without_shell_overrides(), HOME=str(work / "home"), XDG_CONFIG_HOME=str(work / "config"),
               XDG_CACHE_HOME=str(work / "cache"), XDG_DATA_HOME=str(work / "data"),
               XDG_STATE_HOME=str(work / "state"), XDG_RUNTIME_DIR=str(work / "runtime"),
               WAYLAND_DISPLAY=str(display), QT_QPA_PLATFORM="wayland", QT_QUICK_BACKEND="software",
               QML_DISABLE_DISK_CACHE="1", ATMOSPHERA_UPGRADELOG_URL="http://127.0.0.1:9",
               XDG_CURRENT_DESKTOP="", NIRI_SOCKET="", HYPRLAND_INSTANCE_SIGNATURE="", SWAYSOCK="",
               LABWC_PID="", DISPLAY="")
    case["prepare"](work, shell, env)
    session = probe_owner_path(shell)
    text = session.read_text()
    missing = sorted(line for line in IMPORTS | case["imports"] if line not in text.splitlines())
    text = text.replace("import Quickshell\n", "import Quickshell\n" + "".join(line + "\n" for line in missing), 1)
    probe = (FIXTURES / "steps.qml.in").read_text() + (FIXTURES / case["probe"]).read_text()
    session.write_text(inject_probe(text, probe))

    execution = run_harness(private_session(work / "runtime", ["qs", "-p", shell, "--no-color"]), work, env, budget)
    log = (work / "shell.log").read_text(errors="replace").splitlines()
    rows = [json.loads(line.split("SURFACE_CASE ", 1)[1]) for line in log if "SURFACE_CASE " in line]
    errors = [line for line in log if re.search(r"Failed to load configuration|TypeError:|ReferenceError:|SyntaxError:", line)]
    done = any("SURFACE_DONE" in line for line in log)
    receipt = dict(case=name, passed=done and bool(rows) and not errors and all(row["passed"] for row in rows),
                   finished=done, steps=rows, qml_errors=errors)
    write_receipt(work, receipt, execution)
    for row in rows:
        detail = "" if row["passed"] else f": got {json.dumps(row['actual'])}, expected {json.dumps(row['expected'])}"
        print(f"{'PASS' if row['passed'] else 'FAIL'} {name}: {row['name']}{detail}")
    for line in errors:
        print(f"ERROR {name}: {line}")
    if not done:
        print(f"FAIL {name}: the case did not finish, see {work / 'shell.log'}")
    return receipt["passed"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--case", action="append", choices=sorted(CASES), help="default: every case")
    add_execution_arguments(parser)
    args = parser.parse_args()
    source, workspace = args.source.resolve(), args.workspace.resolve()
    check_execution_paths(parser, workspace, source=source)
    workspace.mkdir()
    results = [run_case(name, source, workspace / name, args.budget) for name in args.case or CASES]
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
