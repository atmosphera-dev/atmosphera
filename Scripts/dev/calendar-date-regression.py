#!/usr/bin/env python3
"""Run the calendar date units where days change length and where they do not."""
import os
from pathlib import Path
import shutil
import subprocess

FIXTURE = Path(__file__).resolve().parent / "fixtures/tst_calendar_date.qml"


def main():
    runner = shutil.which("qmltestrunner") or "/usr/lib/qt6/bin/qmltestrunner"
    for zone in ("America/Los_Angeles", "UTC"):
        subprocess.run([runner, "-input", str(FIXTURE)], check=True, timeout=60,
                       env=dict(os.environ, TZ=zone, QT_QPA_PLATFORM="offscreen"))
        print(f"Calendar dates in {zone}: PASS")


if __name__ == "__main__":
    main()
