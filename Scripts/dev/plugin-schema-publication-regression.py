#!/usr/bin/env python3
"""Exercise the runtime schema compiler's immutable-cache publication."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import runpy
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from workspace_guard import require_disk_backed_paths


COMPILER = Path(__file__).resolve().parents[1] / "python/src/settings/plugin-schema.py"


def invoke(command, cache, expected):
    result = subprocess.run(
        [*command, "--runtime-store", str(cache)], capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    path = Path(json.loads(result.stdout)["file"])
    assert path.parent.name == hashlib.sha256(expected).hexdigest(), path
    assert path.read_bytes() == expected, path
    assert list(path.parent.iterdir()) == [path], path.parent
    return path


def rejection(command, cache):
    result = subprocess.run(
        [*command, "--runtime-store", str(cache)], capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 1 and not result.stdout, result


def check_atomic_rename(publish, root, text):
    expected = text.encode("utf-8")
    real_rename = os.rename
    target = root / hashlib.sha256(expected).hexdigest()
    calls = []

    def observe_rename(source, destination):
        assert destination == target and not target.exists()
        assert (source / "Store.qml").read_bytes() == expected
        assert list(source.iterdir()) == [source / "Store.qml"]
        calls.append(destination)
        real_rename(source, destination)

    with patch.object(os, "rename", side_effect=observe_rename):
        assert publish(root, text) == target / "Store.qml"
    assert calls == [target]

    failed = root / "failed"
    with patch.object(os, "rename", side_effect=OSError("test publication failure")):
        try:
            publish(failed, text)
        except OSError as error:
            assert str(error) == "test publication failure"
        else:
            raise AssertionError("publish did not surface rename failure")
    assert {item.name for item in failed.iterdir()} == {".schema.lock"}
    assert publish(failed, text).read_bytes() == expected


def check_publication(work):
    compiler = runpy.run_path(str(COMPILER))
    manifest = {
        "id": "publication-test", "version": "1.0.0",
        "metadata": {
            "defaultSettings": {"message": "Hello, café"},
            "settingsSchema": {"version": 1, "fields": {"message": {"type": "String"}}},
        },
    }
    overlays = {"version": 1, "plugins": {}}
    plugin = work / "plugin"
    plugin.mkdir()
    manifest_path = plugin / "manifest.json"
    manifest_path.write_text(json.dumps(manifest))
    overlays_path = work / "overlays.json"
    overlays_path.write_text(json.dumps(overlays))
    user, configuration, evidence = (work / name for name in ("settings.json", "config.json", "evidence"))
    command = [
        sys.executable, "-B", str(COMPILER), "--manifest", str(manifest_path), "--overlays", str(overlays_path),
        "--plugin-directory", str(plugin), "--user-file", str(user), "--config-file", str(configuration),
        "--evidence-directory", str(evidence),
    ]
    text = compiler["compile_store"](manifest, overlays, plugin, user, configuration, evidence)
    expected = text.encode("utf-8")
    cache = work / "cache"
    path = invoke(command, cache, expected)
    original = path.stat()
    assert stat.S_IMODE(original.st_mode) == 0o600
    assert invoke(command, cache, expected).stat().st_ino == original.st_ino

    path.write_bytes(expected[:16])
    assert invoke(command, cache, expected) == path
    print("PASS truncated cache recovers through the runtime CLI")
    path.unlink()
    assert invoke(command, cache, expected) == path
    print("PASS empty cache recovers through the runtime CLI")

    concurrent_cache = work / "concurrent"
    with ThreadPoolExecutor(max_workers=6) as workers:
        results = list(workers.map(lambda _: invoke(command, concurrent_cache, expected), range(6)))
    assert len(set(results)) == 1
    assert {entry.name for entry in concurrent_cache.iterdir()} == {".schema.lock", path.parent.name}
    print("PASS concurrent publishers reuse one complete cache")

    foreign = path.parent / "foreign"
    foreign.write_bytes(b"retain me")
    rejection(command, cache)
    assert foreign.read_bytes() == b"retain me" and path.read_bytes() == expected

    symlink_cache = work / "symlink"
    symlink_cache.mkdir()
    target = symlink_cache / path.parent.name
    target.symlink_to(path.parent, target_is_directory=True)
    rejection(command, symlink_cache)
    assert target.is_symlink() and path.read_bytes() == expected
    print("PASS unexpected entries and directory symlinks are retained and refused")

    check_atomic_rename(compiler["publish_runtime_store"], work / "atomic", text)
    print("PASS complete bytes before rename; failed staging is cleaned and retry succeeds")


def main():
    temporary = Path(os.environ["TMPDIR"])
    require_disk_backed_paths(temporary)
    with TemporaryDirectory(dir=temporary, prefix="plugin-schema-") as directory:
        check_publication(Path(directory))


if __name__ == "__main__":
    main()
