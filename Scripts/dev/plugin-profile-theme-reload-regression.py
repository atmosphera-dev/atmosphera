#!/usr/bin/env python3
"""Exercise real shell-profiles apply against the native revision palette route."""
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

from plugin_core_probe import parse_guest_args, put_json, require, run_probe


def stage_plugin(source, plugin):
    """Instrument a disposable copy of the real Main entry, never the catalog checkout."""
    shutil.copytree(source, plugin)
    main = plugin / "Main.qml"
    text = main.read_text()
    legacy = """          AtmoColor.reloadFromDisk(function (colors) {
            if (!lifetime.alive) return
"""
    request = """          if (!_current(request)) { fail(\"profile-origin-retired\"); return }
          var reload = root.pluginApi?.requestProfileThemeReload
          if (typeof reload !== \"function\") { fail(\"profile-colors-reload\"); return }
          var admitted = reload(function (colors) {
            if (!lifetime.alive || !_current(request)) return
"""
    end = """              wallpapers(entries)
            })
          })
"""
    refusal = '          if (!admitted) fail("profile-colors-reload")\n'
    if legacy in text:
        # Before the first catalog cohort, stage the corresponding request only.
        require(text.count(legacy) == text.count(end) == 1, "legacy palette request anchors")
        text = text.replace(legacy, request).replace(end, end + refusal)
    for anchor, insertion in (
        ('  signal operationCompleted(var result)\n', '  signal m7ReloadAdmitted()\n  signal m7ReloadDelivered()\n'),
        ('          var admitted = reload(function (colors) {\n', '            root.m7ReloadDelivered()\n'),
        (refusal, '          else root.m7ReloadAdmitted()\n'),
    ):
        require(text.count(anchor) == 1, "profile reload observer anchor: " + anchor.strip())
        text = text.replace(anchor, anchor + insertion)
    main.write_text(text)


def stage(config, plugin, case):
    manifest = json.loads((plugin / "manifest.json").read_text())
    require(manifest["entryPoints"]["main"] == "Main.qml", "real Main entry")
    require(tuple(map(int, manifest["minAtmospheraVersion"].split("."))) >= (0, 14, 0), "0.14 floor")
    settings = config / "settings" / "plugins"
    settings.mkdir(parents=True)
    saved = config / "profiles" / "saved"
    (saved / "settings").mkdir(parents=True)
    image = config / "target.png"
    image.write_bytes(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a3ioAAAAASUVORK5CYII="))
    roles = "Primary OnPrimary Secondary OnSecondary Tertiary OnTertiary Standout OnStandout Error OnError Surface OnSurface SurfaceVariant OnSurfaceVariant Outline Shadow Hover OnHover".split()
    states = {"shell-profiles": {"enabled": False, "sourceUrl": None}}
    for path, color, edge, enabled in ((config, "#abcdef", "top", False), (saved, "#123456", "bottom", True)):
        put_json(path / "settings.json", {"settingsVersion": 62})
        put_json(path / "settings" / "bar.json", {"position": edge})
        # Observe palette publication order independently of visual transitions.
        put_json(path / "settings" / "general.json", {"animationDisabled": True})
        put_json(path / "colors.json", {"m" + role: color for role in roles})
        states["shell-profiles"]["enabled"] = enabled
        put_json(path / "plugins.json", {"version": 6, "states": states, "sources": []})
    put_json(settings / "shell-profiles.json", {"lastAppliedProfile": "previous", "backupEnabled": False})
    if case == "failed-load":
        (saved / "colors.json").write_text("not valid JSON\n")
    entries = {str(path.relative_to(saved)): {"present": True, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
               for path in saved.rglob("*.json")}
    marker = settings / "shell-profiles.json"
    (saved / "settings" / "plugins").mkdir()
    shutil.copyfile(marker, saved / "settings" / "plugins" / marker.name)
    entries["settings/plugins/" + marker.name] = {"present": True, "sha256": hashlib.sha256(marker.read_bytes()).hexdigest()}
    put_json(saved / "_config-files.json", {"format": 2, "entries": entries})
    put_json(saved / "wallpapers.json", {"screens": [{"name": "Virtual-1", "light": str(image), "dark": str(image)}]})
    return manifest, image, marker


def main():
    source, output, session, args = parse_guest_args(__doc__, arguments={
        "--plugins": {"type": Path, "required": True},
        "--case": {"choices": ("apply", "failed-load", "retired", "staging"), "required": True}})
    with tempfile.TemporaryDirectory(prefix="m7p-", dir=os.environ["TMPDIR"]) as scratch:
        work = Path(scratch)
        config = work / "config"
        catalog_plugin = (args.plugins / "shell-profiles").resolve()
        require(catalog_plugin.is_relative_to(Path.home() / "Projects" / "plugin-overlay"), "guest catalog path")
        plugin = work / "shell-profiles"
        stage_plugin(catalog_plugin, plugin)
        manifest, image, marker = stage(config, plugin, args.case)
        session.update(M7_PROFILE_CASE=args.case, M7_PROFILE_IMAGE=str(image), M7_PROFILE_MANIFEST=json.dumps(manifest),
                       M7_PROFILE_PLUGIN=str(plugin))
        rc, log = run_probe(source, work, output, "plugin-profile-theme-reload.qml", session, config=config)
        applied = json.loads(marker.read_text())["lastAppliedProfile"]
        put_json(output / "result.json", {"case": args.case, "exit": rc, "persistedLastApplied": applied})
    print(f"{args.case}: qs exit {rc}, persisted last-applied {applied}")
    return int(not (rc == 0 and f"PROFILE_THEME_RELOAD_PASS {args.case}" in log
                    and applied == ("saved" if args.case in ("apply", "staging") else "previous")))


if __name__ == "__main__":
    raise SystemExit(main())
