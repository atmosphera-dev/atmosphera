#!/usr/bin/env python3
"""Disk operations for the plugin lifecycle. Only install selection is mutable."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
KEY = re.compile(r"(?:(?:[a-f0-9]{6}|builtin):)?[a-zA-Z0-9_-]+")
SELECTION = ".versions.json"


def read_json(file):
    return json.loads(file.read_text(encoding="utf-8"))


def payload_manifest(path, key, version=None):
    manifest = read_json(path / "manifest.json")
    if not isinstance(manifest, dict) or manifest.get("id") != key.split(":")[-1]:
        raise ValueError(f"Manifest ID does not match {key}")
    actual = manifest.get("version")
    if not isinstance(actual, str) or not VERSION.fullmatch(actual) or version not in (None, actual):
        raise ValueError(f"Invalid manifest version for {key}: {actual}")
    if any(not manifest.get(field) for field in ("name", "author", "description")) or not isinstance(manifest.get("entryPoints"), dict):
        raise ValueError(f"Incomplete manifest for {key}")
    return manifest


def version_path(folder, version):
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise ValueError(f"Invalid version in selection for {folder.name}")
    path = folder / version
    if path.is_symlink():
        raise ValueError(f"Version directory is not an owned copy: {path}")
    return path


def selection(folder):
    try:
        data = read_json(folder / SELECTION)
    except FileNotFoundError:
        return {"active": None, "previous": None}
    if not isinstance(data, dict) or not {"active", "previous"} <= data.keys():
        raise ValueError(f"Invalid selection for {folder.name}")
    for field in ("active", "previous", "bundled"):
        if data.get(field) is not None:
            version_path(folder, data[field])
    return data


def publish(folder, selected):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=folder, prefix=".selection-", delete=False) as file:
            tmp = Path(file.name)
            json.dump(selected, file)
            file.flush()
            os.fsync(file.fileno())
        tmp.replace(folder / SELECTION)
    except OSError:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
        raise


def collect(folder, selected):
    keep = (selected.get("active"), selected.get("previous"))
    try:
        paths = list(folder.iterdir())
    except OSError as err:
        print(f"Could not list unused plugin versions in {folder}: {err}", file=sys.stderr)
        return
    for path in paths:
        try:
            if VERSION.fullmatch(path.name) and path.name not in keep and not path.is_symlink() and path.is_dir():
                shutil.rmtree(path)
        except OSError as err:
            print(f"Could not remove unused plugin version {path}: {err}", file=sys.stderr)


def row(folder, selected):
    active, previous = selected["active"], selected["previous"]
    if active is None:
        return {"manifest": None, "previous": None}
    return {"manifest": payload_manifest(version_path(folder, active), folder.name, active), "previous": previous}


def commit_selection(folder, selected):
    # Build the receipt before the commit point. Maintenance after that point
    # must never turn a successful selection write into a failed operation.
    receipt = row(folder, selected)
    publish(folder, selected)
    collect(folder, selected)
    return receipt


def stage(folder, source):
    folder.mkdir(parents=True, exist_ok=True)
    staged = folder / ".stage"
    if staged.exists():
        shutil.rmtree(staged)
    # Git and local installs take the same validation/publication route. The
    # download and unpublished copy live beneath the install root, on one FS.
    with tempfile.TemporaryDirectory(dir=folder, prefix=".download-") as scratch:
        plugin_id = folder.name.split(":")[-1]
        if source.startswith("file://"):
            payload = Path(source[7:]) / plugin_id
        else:
            repo = Path(scratch) / "repo"
            env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
            subprocess.run(["git", "clone", "--filter=blob:none", "--sparse", "--depth=1", "--quiet", "--", source, repo],
                           env=env, check=True, timeout=45)
            subprocess.run(["git", "-C", repo, "sparse-checkout", "set", "--", plugin_id], env=env, check=True, timeout=30)
            payload = repo / plugin_id
        manifest = payload_manifest(payload, folder.name)
        target = Path(scratch) / "payload"
        shutil.copytree(payload, target, symlinks=True, ignore=lambda path, names: {"settings.json"} if Path(path) == payload else set())
        # An absolute or escaping link defeats the version-root identity.
        for file in target.rglob("*"):
            if file.is_symlink() and (os.path.isabs(file.readlink()) or not file.resolve().is_relative_to(target.resolve())):
                raise ValueError(f"Plugin resource symlink escapes its version: {file.relative_to(target)}")
        manifest = payload_manifest(target, folder.name, manifest["version"])
        target.rename(staged)
    return manifest


def select_staged(folder, version, *, bundled=False):
    selected = selection(folder)
    staged = folder / ".stage"
    payload_manifest(staged, folder.name, version)
    target = version_path(folder, version)
    if target.exists():
        payload_manifest(target, folder.name, version)
        shutil.rmtree(staged)
    else:
        staged.rename(target)
    if selected["active"] != version:
        selected.update(active=version, previous=selected["active"])
    if bundled:
        selected["bundled"] = version
    return commit_selection(folder, selected)


def migrate(root, key):
    folder, legacy = root / key, root / (".flat-" + key)
    if not legacy.exists():
        if not (folder / "manifest.json").is_file():
            return
        payload_manifest(folder, key)
        folder.rename(legacy)
    folder.mkdir(exist_ok=True)
    selected = selection(folder)
    if legacy.exists():
        version = payload_manifest(legacy, key)["version"]
        target = version_path(folder, version)
        # Copy into a scratch sibling and rename whole, so a crash never
        # treats a partially migrated payload as a completed version.
        if not target.exists():
            with tempfile.TemporaryDirectory(dir=folder, prefix=".migration-") as scratch:
                payload = Path(scratch) / "payload"
                shutil.copytree(legacy, payload, symlinks=True)
                old_settings = payload / "settings.json"
                if old_settings.exists():
                    old_settings.replace(folder / "settings.json")
                payload.rename(target)
        payload_manifest(target, key, version)
        if selected["active"] is None:
            selected["active"] = version
            publish(folder, selected)
        if legacy.is_symlink():
            legacy.unlink()
        else:
            shutil.rmtree(legacy)


def refresh_bundled(folder, builtin, selected):
    shipped = Path(builtin) / folder.name.split(":")[-1]
    if not (shipped / "manifest.json").is_file():
        return
    version = payload_manifest(shipped, folder.name)["version"]
    seen = selected.get("bundled") or selected["active"]
    if tuple(map(int, version.split("."))) > tuple(map(int, seen.split("."))):
        stage(folder, "file://" + builtin)
        select_staged(folder, version, bundled=True)


def scan(root, builtin, keys, cold):
    if not root.is_dir():
        return {}
    folders = {path.name for path in root.iterdir() if path.is_dir() and KEY.fullmatch(path.name)}
    if cold:
        folders |= {path.name[6:] for path in root.glob(".flat-*") if KEY.fullmatch(path.name[6:])}
    output = {}
    for key in sorted(folders):
        folder = root / key
        try:
            if folder.is_symlink():
                raise ValueError(f"Install key is not an owned directory: {key}")
            if cold:
                try:
                    migrate(root, key)
                    selected = selection(folder)
                    if key in keys and selected["active"]:
                        refresh_bundled(folder, builtin, selected)
                except (OSError, ValueError, RuntimeError) as error:
                    print(f"Could not prepare plugin {key}: {error}", file=sys.stderr)
            selected = selection(folder)
            item = row(folder, selected)
            if item["manifest"] or (folder / SELECTION).is_file():
                output[key] = item
            if cold:
                collect(folder, selected)
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"Could not read plugin {key}: {error}", file=sys.stderr)
    return output


def main(action, directory, *args):
    root = Path(directory)
    if action in ("scan", "bootstrap"):
        return scan(root, args[0], args[1:], action == "bootstrap")
    key, *args = args
    if not KEY.fullmatch(key):
        raise ValueError(f"Invalid install key: {key}")
    folder = root / key
    if folder.is_symlink():
        raise ValueError(f"Install key is not an owned directory: {key}")
    if action == "stage":
        return stage(folder, args[0])
    if action == "seed":
        if (folder / SELECTION).exists() or (folder / "manifest.json").exists():
            return None
        manifest = stage(folder, args[0])
        return select_staged(folder, manifest["version"], bundled=True)
    if action == "activate":
        return select_staged(folder, args[0], bundled=args[1] == "builtin")
    selected = selection(folder)
    if action == "read":
        return row(folder, selected)
    if action == "rollback":
        previous = selected["previous"]
        payload_manifest(version_path(folder, previous), key, previous)
        selected.update(active=previous, previous=selected["active"])
    elif action == "remove":
        selected.update(active=None, previous=None)
    else:
        raise ValueError(f"Unknown install operation: {action}")
    return commit_selection(folder, selected)


if __name__ == "__main__":
    try:
        print(json.dumps(main(*sys.argv[1:])))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
