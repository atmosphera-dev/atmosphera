#!/usr/bin/env python3
"""Hold only image admission while testing the real favorite state owner."""

from pathlib import Path
from tempfile import TemporaryDirectory

from plugin_core_probe import parse_guest_args, put_json, require, run_probe


def exercise(source, output, env, work):
    owner = "Services/UI/WallpaperService.qml"
    candidate = (source / owner).read_text()
    anchor = "  function changeWallpaper(path, screenName, appearanceSlot, onComplete, retentionDirectory, onSettled, automatic, scope) {"
    require(candidate.count(anchor) == 1, "expected one wallpaper admission owner")
    fake = work / "WallpaperService.qml"
    fake.write_text(candidate.replace(anchor, '''  property var fixtureAdmissions: ({})
  function finishFavoriteFixture(path) {
    const admission = fixtureAdmissions[path];
    admission.complete(true, []);
    admission.settle?.({ state: "ready" });
  }
  function changeWallpaper(path, screenName, appearanceSlot, onComplete, retentionDirectory, onSettled, automatic, scope) {
    fixtureAdmissions[path] = { complete: onComplete, settle: onSettled };
    return {};
  }
  function uncalledAdmission(path, screenName, appearanceSlot, onComplete, retentionDirectory, onSettled, automatic, scope) {'''))
    config = work / "config"
    config.mkdir()
    put_json(config / "settings.json", {})
    code, log = run_probe(source, work, output, "wallpaper-favorite-intents.qml", env, {owner: fake})
    for line in log.splitlines():
        if "WALLPAPER_INTENTS:" in line:
            print(line)
    require(code == 0 and "WALLPAPER_INTENTS: [true,true,true,true,true,true,true]" in log
            and "ReferenceError" not in log and "TypeError" not in log, log)


if __name__ == "__main__":
    source, output, env = parse_guest_args(__doc__, loader_workspace=True)
    with TemporaryDirectory(prefix="fi-") as work:
        exercise(source, output, env, Path(work))
