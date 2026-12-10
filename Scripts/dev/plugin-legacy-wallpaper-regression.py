#!/usr/bin/env python3
"""Read unsupported wallpaper packs through the real registry, service and Installed tab."""

from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from plugin_core_probe import manifest, parse_guest_args, put_json, require, run_probe


def snapshot(folder):
    return {str(path.relative_to(folder)): (path.stat().st_ino, sha256(path.read_bytes()).hexdigest() if path.is_file() else None)
            for path in [folder, *folder.rglob("*")]}


def fixture_pack(plugins, key, versioned):
    folder = plugins / key
    payload = folder / "1.0.0" if versioned else folder
    manifest(payload, key.split(":")[-1], "1.0.0")
    info = json.loads((payload / "manifest.json").read_text())
    info["entryPoints"]["wallpapers"] = "."
    put_json(payload / "manifest.json", info)
    (payload / "picture.png").write_bytes(b"original picture")
    if versioned:
        put_json(folder / ".versions.json", {"active": "1.0.0", "previous": None})
        (folder / "data").mkdir()
        (folder / "data/keep").write_bytes(b"original user data")


def exercise(source, output, env, work):
    catalog = work / "catalog"
    catalog_url = catalog.as_uri()
    catalog_hash = sha256(catalog_url.encode()).hexdigest()[:6]
    supported, flat, versioned = [f"{catalog_hash}:{name}" for name in ("supported", "legacy-flat", "legacy-versioned")]
    # A valid old pack can use an ID also known to earlier migrations, and a
    # local source can share the pathname suffix that v5 used to infer ownership.
    retired_v3 = "builtin:noctalia-icons-legacy"
    retired_v5 = "builtin:not-shipped"
    retired_v6 = "aabbcc:hot-corners"
    keys = [supported, flat, versioned, retired_v3, retired_v5, retired_v6]
    config = work / "config"
    plugins = config / "plugins"
    rows = []
    for name in ("supported", "legacy-flat", "legacy-versioned"):
        payload = catalog / name
        manifest(payload, name, "2.0.0")
        rows.append(json.loads((payload / "manifest.json").read_text()))
    put_json(catalog / "registry.json", {"plugins": rows})
    manifest(plugins / supported / "1.0.0", "supported", "1.0.0")
    put_json(plugins / supported / ".versions.json", {"active": "1.0.0", "previous": None})
    for key, in_store in ((flat, False), (versioned, True), (retired_v3, False), (retired_v5, False), (retired_v6, True)):
        fixture_pack(plugins, key, in_store)
    states = {key: {"enabled": True, "sourceUrl": catalog_url} for key in keys}
    states[retired_v3]["sourceUrl"] = (work / "shell/Plugins").as_uri()
    states[retired_v5]["sourceUrl"] = (work / "other/Plugins").as_uri()
    put_json(config / "plugins.json", {"version": 2, "states": states,
              "sources": [{"name": "Fixture catalog", "url": catalog_url, "enabled": True}]})
    put_json(config / "settings.json", {"plugins": {"autoUpdate": False, "notifyUpdates": False}})
    before = {key: snapshot(plugins / key) for key in keys[1:]}
    rc, log = run_probe(source, work, output, "plugin-legacy-wallpaper-probe.qml",
                        dict(env, LANG="en_US.UTF-8", LEGACY_WALLPAPER_KEYS=json.dumps(keys)))
    deltas = [key for key in keys[1:] if not (plugins / key).is_dir() or before[key] != snapshot(plugins / key)]
    if deltas:
        print("Legacy install inventory changed:", ", ".join(deltas))
    passed = re.findall(r"LEGACY_WALLPAPER_PASS: (.+)$", log, re.MULTILINE)
    require(rc == 0 and passed == ["startup", "reload", "update"] and not deltas, (output / "run.log").as_posix())
    saved = json.loads((config / "plugins.json").read_text())["states"]
    require(all(saved[key] == states[key] for key in keys[1:]), "unsupported states changed on disk")
    print("Legacy startup, reload and update: translated reason; same state, inodes and bytes.")


if __name__ == "__main__":
    source, output, env = parse_guest_args(__doc__, loader_workspace=True)
    with TemporaryDirectory(prefix="lp-") as work:
        exercise(source, output, env, Path(work))
