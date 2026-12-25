"""Run real product QML in a small disposable shell tree with stub singletons.

Guest-only support for the focused service regressions. A tree holds copies of
the product files under test plus the caller's stubs, an isolated profile and an
offscreen Quickshell. The shell reports through check() and finish().
"""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ERRORS = re.compile(r"ReferenceError|TypeError|SyntaxError|Cannot assign|Binding loop|is not a type"
                    r"|Failed to load configuration|is not installed")
# They win over HOME and the XDG paths, so a caller's own must not reach a test.
PROFILE_OVERRIDES = ("ATMOSPHERA_CONFIG_DIR", "ATMOSPHERA_CACHE_DIR", "ATMOSPHERA_STATE_DIR", "ATMOSPHERA_SETTINGS_FILE")
REPORT = """
  property int failures: 0
  function check(name, actual, expected) {
    const passed = JSON.stringify(actual) === JSON.stringify(expected);
    if (!passed)
      failures++;
    console.log("CASE " + (passed ? "PASS " : "FAIL ") + name + (passed ? "" : ": " + JSON.stringify(actual) + " expected " + JSON.stringify(expected)));
  }
  function finish() {
    console.log("CASES DONE");
    // Not connected yet while the shell is still loading.
    Qt.callLater(() => Qt.exit(failures ? 1 : 0));
  }
"""


class Tree:
    def __init__(self, source, root):
        self.source, self.root = Path(source), Path(root)
        for name in ("r", "home", "config", "cache", "data", "state", "bin", "tmp"):
            (self.root / name).mkdir(mode=0o700)

    def product(self, *paths):
        """Copy product files or directories. A path the source lacks is skipped."""
        for path in paths:
            source, target = self.source / path, self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, target, dirs_exist_ok=True)
            elif source.is_file():
                shutil.copyfile(source, target)

    def product_shell(self):
        """Copy everything a shell with the real services needs."""
        self.product("Commons", "Helpers", "Modules", "Services", "Widgets", "Assets", "Configs", "Shaders", "Bindings", "Portals",
                     "Scripts/python", "Scripts/bash", "VERSION", "CHANGELOG.md")

    def write(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return target

    def singleton(self, path, body):
        self.write(path, "pragma Singleton\nimport QtQuick\nimport Quickshell\nimport qs.Commons\nSingleton {\n"
                   + body + "\n}\n")

    def program(self, name, body):
        """Put a stand-in for an external program first on PATH."""
        self.write("bin/" + name, "#!/bin/sh\n" + body + "\n").chmod(0o755)

    def shell(self, imports, body):
        self.write("shell.qml", "import QtQuick\nimport Quickshell\nimport Quickshell.Io\n" + imports
                   + "\nShellRoot {\n  id: root\n" + REPORT + body + "\n}\n")

    def environment(self, session=False, **extra):
        """session: use the guest's Wayland session, for product files that need its panel windows."""
        root = self.root
        display = Path(os.environ["XDG_RUNTIME_DIR"], os.environ["WAYLAND_DISPLAY"]) if session else None
        inherited = {name: value for name, value in os.environ.items() if name not in PROFILE_OVERRIDES}
        env = inherited | dict(
            PATH=f"{root / 'bin'}:{os.environ['PATH']}", QT_QPA_PLATFORM="offscreen", HOME=str(root / "home"),
            XDG_CONFIG_HOME=str(root / "config"), XDG_CACHE_HOME=str(root / "cache"), XDG_DATA_HOME=str(root / "data"),
            XDG_STATE_HOME=str(root / "state"), XDG_RUNTIME_DIR=str(root / "r"), TMPDIR=str(root / "tmp"),
            TREE=str(root)) | extra
        env.pop("WAYLAND_DISPLAY", None)
        if session:
            env.update(QT_QPA_PLATFORM="wayland", WAYLAND_DISPLAY=str(display))
        return env

    def run(self, seconds=20, **extra):
        """Return (exit status, log). Waiting ends with the shell, not a clock."""
        result = subprocess.run(["dbus-run-session", "--", "timeout", "--kill-after=2", str(seconds),
                                 "qs", "-p", str(self.root), "--no-color"],
                                capture_output=True, text=True, timeout=seconds + 10, env=self.environment(**extra))
        return result.returncode, result.stdout + result.stderr


class TreeTest(unittest.TestCase):
    source = Path(__file__).resolve().parents[2]

    def tree(self):
        directory = tempfile.TemporaryDirectory(prefix="qt-")
        self.addCleanup(directory.cleanup)
        return Tree(self.source, directory.name)

    def assertUnitsPass(self, fixture):
        """Run a QtTest file of Scripts/dev/fixtures."""
        runner = shutil.which("qmltestrunner") or "/usr/lib/qt6/bin/qmltestrunner"
        result = subprocess.run([runner, "-input", str(self.source / "Scripts/dev/fixtures" / fixture)],
                                capture_output=True, text=True, timeout=60, env=dict(os.environ, QT_QPA_PLATFORM="offscreen"))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def assertShellPasses(self, tree, **options):
        status, log = tree.run(**options)
        self.assertIn("CASES DONE", log, log)
        self.assertNotIn("CASE FAIL", log, log)
        self.assertIsNone(ERRORS.search(log), log)
        self.assertEqual(status, 0, log)
        return log


def main():
    """unittest.main with --source, so a regression can also run on a parent tree."""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--source", type=Path)
    known, rest = parser.parse_known_args()
    if known.source:
        TreeTest.source = known.source.resolve()
    unittest.main(argv=[sys.argv[0], *rest], verbosity=2)
