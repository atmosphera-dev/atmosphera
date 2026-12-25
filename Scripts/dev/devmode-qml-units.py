#!/usr/bin/env python3
"""Run the DevMode JavaScript unit fixture in an isolated Quickshell process."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from fixture_profile import without_shell_overrides


def main():
    source = Path(__file__).resolve().parents[2]
    fixture = source / "Scripts/dev/fixtures/devmode-qml-units.qml"
    with tempfile.TemporaryDirectory(prefix="dmq-", dir=os.environ["TMPDIR"]) as runtime:
        env = dict(without_shell_overrides(), XDG_RUNTIME_DIR=runtime, QT_QPA_PLATFORM="offscreen",
                   QML_DISABLE_DISK_CACHE="1")
        env.pop("WAYLAND_DISPLAY", None)
        # Quickshell resolves JS imports only within the config root. Stage the
        # fixture alone with the real helpers to keep it independent of its peers.
        config = Path(runtime) / "config"
        helpers = config / "Helpers"
        helpers.mkdir(parents=True)
        for script in ("DevModeReload.js", "PluginSourceIdentity.js", "sha256.js"):
            shutil.copyfile(source / "Helpers" / script, helpers / script)
        entry = config / "shell.qml"
        entry.write_text(fixture.read_text().replace('"../../../Helpers/', '"./Helpers/'))
        result = subprocess.run(["qs", "-n", "-p", entry, "--no-color"], env=env,
                                text=True, errors="replace", capture_output=True, timeout=25)
    output = result.stdout + result.stderr
    print(output, end="")
    return int(result.returncode != 0 or "DEVMODE_QML_UNITS_OK" not in output)


if __name__ == "__main__":
    sys.exit(main())
