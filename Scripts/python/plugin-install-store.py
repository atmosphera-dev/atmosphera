#!/usr/bin/env python3
"""Disk operations for installed plugin versions and per-plugin data."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit


VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
KEY = re.compile(r"(?:(?:[a-f0-9]{6}|builtin):)?[a-zA-Z0-9_-]+")
SELECTION = ".versions.json"
FILE_ENTRIES = {
    "main", "barWidget", "desktopWidget", "controlCenterWidget", "launcherProvider",
    "lockScreen", "panel", "settings", "desktopWidgetSettings", "icons",
}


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


def admitted_manifest(path, key, version=None):
    manifest = payload_manifest(path, key, version)
    root = path.resolve()
    for entry, relative in manifest["entryPoints"].items():
        if entry not in FILE_ENTRIES and entry != "wallpapers":
            continue  # Unknown entry points belong to newer/different shells.
        expected = "directory" if entry == "wallpapers" else "file"
        if not isinstance(relative, str) or not relative.strip() or "\x00" in relative:
            raise ValueError(f"{key}: {entry} must name a relative {expected}")
        target = Path(relative)
        if target.is_absolute() or ".." in target.parts:
            raise ValueError(f"{key}: {entry} must name a relative {expected} inside its version")
        target = root / target
        if not target.resolve().is_relative_to(root) or not (target.is_dir() if entry == "wallpapers" else target.is_file()):
            raise ValueError(f"{key}: {entry} is not a {expected} inside its version: {relative}")
    return manifest


@contextmanager
def acquired_source(source, entry, scratch_root=None):
    if not source or not source.strip():
        raise ValueError("Missing URL for plugin source")
    if source.startswith("file://"):
        # This is the shell's literal local-path spelling, not URI decoding.
        path = Path(source[7:])
        if not path.is_absolute() or not path.is_dir():
            raise ValueError("Missing URL or invalid local plugin source directory")
        yield path / entry
        return
    source = source.strip()
    if any(ord(char) < 32 or ord(char) == 127 for char in source):
        raise ValueError("Invalid plugin source URL")
    if "://" in source:
        url = urlsplit(source)
        valid = url.scheme in ("https", "http", "ssh", "git", "git+ssh", "ssh+git") and bool(url.hostname and url.path)
    else:
        # Git supports scp-like SSH syntax and on-disk repositories as well.
        valid = not source.startswith("-") and (
            Path(source).is_dir() or re.fullmatch(r"(?:[^\s/@:]+@)?(?:[^\s/:]+|\[[0-9a-fA-F:]+\]):[^:].*", source))
    if not valid:
        raise ValueError("Unsupported plugin source URL")
    with tempfile.TemporaryDirectory(dir=scratch_root, prefix=".plugin-source-") as scratch:
        repo = Path(scratch) / "repo"
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
        subprocess.run(["git", "-c", "protocol.allow=never", "-c", "protocol.file.allow=always", "-c", "protocol.http.allow=always",
                        "-c", "protocol.https.allow=always", "-c", "protocol.ssh.allow=always", "-c", "protocol.git.allow=always",
                        "clone", "--filter=blob:none", "--sparse", "--depth=1", "--quiet", "--", source, repo],
                       env=env, check=True, timeout=45)
        if entry != "registry.json":
            subprocess.run(["git", "-C", repo, "sparse-checkout", "set", "--", entry], env=env, check=True, timeout=30)
        yield repo / entry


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


@contextmanager
def data_lifetime(folder):
    # A canceled runtime load may still have an ensure process in flight.
    # Serialize it with remove without creating another persistent file.
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield folder / "data"
    finally:
        os.close(fd)


def ensure_data(folder):
    with data_lifetime(folder) as data:
        if selection(folder)["active"] is None:
            raise ValueError(f"No installed version for {folder.name}")
        if data.is_symlink():
            raise ValueError(f"Plugin data directory is not an owned directory: {data}")
        data.mkdir(mode=0o700, exist_ok=True)


def remove(folder):
    with data_lifetime(folder) as data:
        selected = selection(folder)
        selected.update(active=None, previous=None)
        receipt = commit_selection(folder, selected)
        try:
            if data.is_symlink() or not data.is_dir():
                data.unlink(missing_ok=True)
            else:
                shutil.rmtree(data)
        except OSError as err:
            print(f"Could not remove plugin data directory {data}: {err}", file=sys.stderr)
        return receipt


def stage(folder, source):
    folder.mkdir(parents=True, exist_ok=True)
    staged = folder / ".stage"
    if staged.exists():
        shutil.rmtree(staged)
    plugin_id = folder.name.split(":")[-1]
    with acquired_source(source, plugin_id, folder) as payload:
        version = payload_manifest(payload, folder.name)["version"]
        retained = version_path(folder, version)
        # No copy of candidate bytes is needed when activation will keep an
        # immutable version, but still validate those exact retained bytes.
        if retained.exists():
            return admitted_manifest(retained, folder.name, version)
        with tempfile.TemporaryDirectory(dir=folder, prefix=".download-") as scratch:
            target = Path(scratch) / "payload"
            shutil.copytree(payload, target, symlinks=True, ignore=lambda path, names: {"settings.json"} if Path(path) == payload else set())
            # An absolute or escaping link defeats the version-root identity.
            for file in target.rglob("*"):
                if file.is_symlink() and (os.path.isabs(file.readlink()) or not file.resolve().is_relative_to(target.resolve())):
                    raise ValueError(f"Plugin resource symlink escapes its version: {file.relative_to(target)}")
            manifest = admitted_manifest(target, folder.name, version)
            target.rename(staged)
            return manifest


def select_staged(folder, version, *, bundled=False):
    selected = selection(folder)
    staged = folder / ".stage"
    target = version_path(folder, version)
    if staged.exists():
        if target.exists():
            raise ValueError(f"Version selection changed after staging: {folder.name} {version}")
        admitted_manifest(staged, folder.name, version)
        staged.rename(target)
    else:
        admitted_manifest(target, folder.name, version)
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
        manifest = stage(folder, "file://" + builtin)
        select_staged(folder, manifest["version"], bundled=True)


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
    if action == "catalog":
        with acquired_source(args[0], "registry.json") as catalog:
            return read_json(catalog)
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
    if action == "ensure-data":
        return ensure_data(folder)
    if action == "remove":
        return remove(folder)
    selected = selection(folder)
    if action == "read":
        return row(folder, selected)
    if action == "rollback":
        previous = selected["previous"]
        payload_manifest(version_path(folder, previous), key, previous)
        selected.update(active=previous, previous=selected["active"])
    else:
        raise ValueError(f"Unknown install operation: {action}")
    return commit_selection(folder, selected)


if __name__ == "__main__":
    try:
        print(json.dumps(main(*sys.argv[1:])))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
