#!/usr/bin/env python3
"""Exercise the native wallpaper retarget and a fresh SettingsStore read.

Run in the project's assigned niri test VM, with a disk-backed TMPDIR.
Use a disposable shell copy and a new work directory in that VM.
"""

import argparse
import json
from pathlib import Path
import subprocess

from fixture_profile import without_shell_overrides


def exercise(shell, work):
    work.mkdir()
    env = dict(without_shell_overrides(), QML_DISABLE_DISK_CACHE="1")
    for key, name in {"HOME": "home", "TMPDIR": "tmp", "XDG_CONFIG_HOME": "config",
                      "XDG_CACHE_HOME": "cache", "XDG_STATE_HOME": "state",
                      "XDG_DATA_HOME": "data"}.items():
        directory = work / name
        directory.mkdir()
        env[key] = str(directory)
    config = work / "config"
    (config / "settings").mkdir()
    legacy = config / "settings.json"
    shard = config / "settings/wallpaper.json"
    env.update(ATMOSPHERA_CONFIG_DIR=str(config), ATMOSPHERA_SETTINGS_FILE=str(legacy),
               ATMOSPHERA_CACHE_DIR=str(work / "cache"), ATMOSPHERA_STATE_DIR=str(work / "state"))
    old_favorite = {"path": "/old/pack/second.jpg", "appearance": "dark", "paletteColors": ["#112233", "#445566"]}
    old = {"settingsVersion": 65, "wallpaper": {"directory": "/old/pack", "favorites": [old_favorite]}}
    legacy_before = (json.dumps(old) + "\n").encode()
    legacy.write_bytes(legacy_before)
    unrelated = {"fillMode": "fit", "futureKey": False}
    shard.write_text(json.dumps(unrelated) + "\n")
    expected = dict(unrelated, directory="/new/pack", favorites=[dict(old_favorite, path="/new/pack/second.jpg")])
    source = Path(__file__).with_name("fixtures") / "wallpaper-retarget-settings.qml"
    entry = shell / "wallpaper-retarget-settings.qml"
    with entry.open("xb") as fixture:
        fixture.write(source.read_bytes())
    try:
        for mode in ("saved", "restart"):
            env["WALLPAPER_RETARGET_RESTART"] = "1" if mode == "restart" else "0"
            with (work / f"{mode}.log").open("xb") as log:
                result = subprocess.run(["qs", "--no-color", "-p", str(entry)], env=env, stdout=log,
                                        stderr=subprocess.STDOUT, timeout=25, check=False)
            text = (work / f"{mode}.log").read_text()
            assert result.returncode == 0 and f"WALLPAPER_RETARGET_SETTINGS_PASS: {mode}" in text, text[-2500:]
            assert not any(error in text for error in ("TypeError:", "ReferenceError:", "SyntaxError:")), text
            assert legacy.read_bytes() == legacy_before, "legacy settings changed"
            assert json.loads(shard.read_text()) == expected, "native shard lost or changed an unrelated value"
            print(f"WALLPAPER_RETARGET_SETTINGS_PASS: {mode}, exact shard contents and unchanged legacy bytes")
    finally:
        entry.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shell", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    exercise(args.shell.resolve(), args.work.resolve())


if __name__ == "__main__":
    main()
