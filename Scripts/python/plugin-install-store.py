#!/usr/bin/env python3
"""Disk operations for installed plugin versions and per-plugin data."""
from contextlib import contextmanager, nullcontext
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

from src.filechooser.profile_migration import retarget_profile as retarget_chooser_profile
from src.wallpaper_migration import rewrite_builtin_wallpaper_paths


VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
KEY = re.compile(r"(?:(?:[a-f0-9]{6}|builtin):)?[a-zA-Z0-9_-]+")
SELECTION = ".versions.json"
STAGE = ".stage"
RETAINED_STAGE = ".stage-retained"
# The exact files shipped in atmosphera-wallpapers 1.0.0 (Atmosphera v0.14.0).
# A matching registry identity does not establish that the payload is unedited.
LEGACY_WALLPAPER_HASHES = {
    "abstract-dark.png": "294ad54c6f52b4c75885fe913fb58a4f3583f284b597db76deb9af91c475516b",
    "big-sur-6.jpg": "5a2a1991df790afb968dd8c25624a997d8ada8b10862171087f34e3bc6aa3f9f",
    "manifest.json": "5e339440a759f389ac38049bc3e8e20e2355c9c9488ab79030bf76683c36bb39",
}
FILE_ENTRIES = {
    "main", "barWidget", "desktopWidget", "controlCenterWidget", "launcherProvider",
    "lockScreen", "panel", "settings", "desktopWidgetSettings", "icons", "wallpapers",
}
LEGACY_WALLPAPER_PACK = "legacy-wallpaper-pack"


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


def is_legacy_wallpaper_pack(payload, manifest):
    """Recognize the old directory contract independently of plugin identity."""
    entry = manifest["entryPoints"].get("wallpapers")
    if not isinstance(entry, str) or not entry.strip() or "\x00" in entry:
        return False
    relative = Path(entry)
    if relative.is_absolute() or ".." in relative.parts:
        return False
    root = payload.resolve()
    target = root / relative
    return relative.suffix != ".qml" or (target.resolve().is_relative_to(root) and target.is_dir())


def admitted_manifest(path, key, version=None):
    manifest = payload_manifest(path, key, version)
    if is_legacy_wallpaper_pack(path, manifest):
        raise ValueError(f"{key}: wallpapers must name a QML view")
    root = path.resolve()
    for entry, relative in manifest["entryPoints"].items():
        if entry not in FILE_ENTRIES:
            continue  # Unknown entry points belong to newer/different shells.
        if not isinstance(relative, str) or not relative.strip() or "\x00" in relative:
            raise ValueError(f"{key}: {entry} must name a relative file")
        target = Path(relative)
        if target.is_absolute() or ".." in target.parts:
            raise ValueError(f"{key}: {entry} must name a relative file inside its version")
        if entry == "wallpapers" and target.suffix != ".qml":
            raise ValueError(f"{key}: wallpapers must name a QML view")
        target = root / target
        if not target.resolve().is_relative_to(root) or not target.is_file():
            raise ValueError(f"{key}: {entry} is not a file inside its version: {relative}")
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
    if "cleanupPending" in data and (data["cleanupPending"] is not True or data["active"] is not None or data["previous"] is not None):
        raise ValueError(f"Invalid pending uninstall for {folder.name}")
    return data


def publish(folder, selected):
    publish_json(folder / SELECTION, selected)


def publish_json(path, value):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}-", delete=False) as file:
            tmp = Path(file.name)
            json.dump(value, file)
            file.flush()
            os.fsync(file.fileno())
        tmp.replace(path)
    except OSError:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
        raise


def publish_wallpaper_cache(path, cache):
    publish_json(path, cache)
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def process_start(pid):
    try:
        # comm may contain spaces and parentheses; starttime is field 22.
        fields = Path(f"/proc/{pid}/stat").read_text(errors="surrogateescape").rsplit(")", 1)[1].split()
    except (FileNotFoundError, ProcessLookupError):
        return None
    return None if fields[0] in ("Z", "X") else fields[19]


def boot_id():
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip()


def kept_versions(selected):
    return {selected["active"], selected["previous"]} | {
        record["version"] for record in selected.get("captures", {}).values() if record["held"]
    }


def live_captures(folder, selected):
    captures = selected.get("captures", {})
    if not captures:
        return {}
    boot = boot_id()
    return {token: record for token, record in captures.items()
            if record["boot"] == boot and process_start(record["pid"]) == record["start"]
            and version_path(folder, record["version"]).is_dir()}


def collect(folder, selected):
    keep = kept_versions(selected)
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
        return {"manifest": None, "previous": None, "cleanupPending": selected.get("cleanupPending", False)}
    return {"manifest": payload_manifest(version_path(folder, active), folder.name, active), "previous": previous}


def unsupported_wallpaper_row(folder):
    """Inspect active and pre-version-store payloads without owning a write lock."""
    selected = selection(folder)
    active = selected["active"]
    paths = [folder, folder.with_name(".flat-" + folder.name)]
    if active is not None:
        paths.insert(0, version_path(folder, active))
    for payload in paths:
        if not (payload / "manifest.json").is_file():
            continue
        manifest = payload_manifest(payload, folder.name, active if payload.parent == folder else None)
        if is_legacy_wallpaper_pack(payload, manifest):
            return {"manifest": manifest, "previous": None, "unsupported": LEGACY_WALLPAPER_PACK}
    return None


def capture_receipt(folder, selected, token):
    record = selected.get("captures", {}).get(token)
    if not record:
        return None
    return {"activationId": record["activationId"], "oldVersion": record["old"], "newVersion": record["version"],
            "installedDir": str(version_path(folder, record["version"])), "held": record["held"]}


def expire_captures(folder, selected):
    if "captures" not in selected:
        return False
    previous = selected["captures"]
    selected["captures"] = live_captures(folder, selected)
    keep = kept_versions(selected)
    # Expire released records before deleting any of their bytes. A later
    # install of the same version string is not the same captured payload.
    captures = {token: record for token, record in selected.pop("captures").items() if record["version"] in keep}
    if captures:
        selected["captures"] = captures
    return not previous or previous != captures


def commit_selection(folder, selected, token=None):
    # Build the receipt before the commit point. Best-effort payload
    # collection is independent of the successful selection write.
    expire_captures(folder, selected)
    receipt = row(folder, selected)
    if token is not None:
        receipt["capture"] = capture_receipt(folder, selected, token)
    publish(folder, selected)
    collect(folder, selected)
    return receipt


@contextmanager
def install_transaction(folder):
    # This inode belongs to the key, not to a particular layout or payload.
    # Keep it across removals and migrations; locking does not require listing
    # the payload directory, which is only needed for best-effort collection.
    lock = folder.with_name(".lock-" + folder.name)
    fd = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError(f"Install lock is not a regular file: {lock}")
        fcntl.flock(fd, fcntl.LOCK_EX)
        if folder.is_symlink():
            raise ValueError(f"Install key is not an owned directory: {folder.name}")
        yield
    finally:
        os.close(fd)


def ensure_data(folder):
    with install_transaction(folder):
        data = folder / "data"
        if selection(folder)["active"] is None:
            raise ValueError(f"No installed version for {folder.name}")
        if data.is_symlink():
            raise ValueError(f"Plugin data directory is not an owned directory: {data}")
        data.mkdir(mode=0o700, exist_ok=True)


def finish_removal(folder, selected):
    if not selected.get("cleanupPending"):
        return
    data = folder / "data"
    try:
        try:
            mode = data.lstat().st_mode
        except FileNotFoundError:
            pass  # A previous attempt may have deleted it already.
        else:
            if stat.S_ISDIR(mode):
                shutil.rmtree(data)
            else:
                data.unlink()
    except OSError as err:
        raise RuntimeError(f"Could not remove plugin data directory {data}: {err}") from err
    del selected["cleanupPending"]
    publish(folder, selected)


def remove(folder):
    with install_transaction(folder):
        selected = selection(folder)
        if not selected.get("cleanupPending"):
            # Retire the runtime selection before deleting data. Persist the
            # intent in that same write so any interruption leaves a retry.
            selected.update(active=None, previous=None, cleanupPending=True)
            selected.pop("captures", None)
            commit_selection(folder, selected)
        finish_removal(folder, selected)
        return row(folder, selected)


def stage_payload(folder, payload, selected):
    for name in (STAGE, RETAINED_STAGE):
        staged = folder / name
        if staged.exists():
            shutil.rmtree(staged)
    version = payload_manifest(payload, folder.name)["version"]
    retained = version_path(folder, version)
    staged, source = folder / STAGE, payload
    if retained.exists():
        manifest = admitted_manifest(retained, folder.name, version)
        # Active and previous are protected independently of captures. No
        # copy is needed at all for them (reload may not call activate).
        if version in (selected["active"], selected["previous"]) or version not in kept_versions(selected):
            return manifest
        # Only a version kept solely by a capture needs a snapshot across
        # acknowledgement. Distinguish this from staging a fresh install.
        staged, source = folder / RETAINED_STAGE, retained
    with tempfile.TemporaryDirectory(dir=folder, prefix=".download-") as scratch:
        target = Path(scratch) / "payload"
        shutil.copytree(source, target, symlinks=True, ignore=lambda path, names: {"settings.json"} if source == payload and Path(path) == source else set())
        # An absolute or escaping link defeats the version-root identity.
        for file in target.rglob("*"):
            if file.is_symlink() and (os.path.isabs(file.readlink()) or not file.resolve().is_relative_to(target.resolve())):
                raise ValueError(f"Plugin resource symlink escapes its version: {file.relative_to(target)}")
        manifest = admitted_manifest(target, folder.name, version)
        target.rename(staged)
        return manifest


def select_version(folder, selected, version, capture=()):
    token = None
    if capture:
        token, raw_pid, old, new = capture
        if (selected["active"], version) != (old, new) or old == new:
            raise ValueError("Installed selection changed after update claim")
        pid = int(raw_pid)
        start = process_start(pid)
        if start is None:
            raise ValueError("Update claim belongs to an exited shell")
    if selected["active"] != version:
        # All paths that select a new lifetime (including migrations) must
        # finish a prior uninstall before exposing any runtime data path.
        finish_removal(folder, selected)
        # The selection and capture share one commit point. Removal keeps
        # this counter so reinstall never reuses an earlier activation ID.
        activation_id = selected.get("activationId", 0) + 1
        selected.update(active=version, previous=selected["active"], activationId=activation_id)
        if token is not None:
            selected.setdefault("captures", {})[token] = {
                "activationId": activation_id, "old": old, "version": version,
                "pid": pid, "boot": boot_id(), "start": start, "held": True,
            }
    return token


def select_staged(folder, selected, version, *, bundled=False, capture=()):
    token = select_version(folder, selected, version, capture)
    staged = folder / STAGE
    snapshot = folder / RETAINED_STAGE
    target = version_path(folder, version)
    if staged.exists():
        if target.exists():
            raise ValueError(f"Version selection changed after staging: {folder.name} {version}")
        admitted_manifest(staged, folder.name, version)
        staged.rename(target)
    elif snapshot.exists():
        admitted_manifest(snapshot, folder.name, version)
        if target.exists():
            admitted_manifest(target, folder.name, version)
            shutil.rmtree(snapshot)
        else:
            snapshot.rename(target)
    else:
        admitted_manifest(target, folder.name, version)
    if bundled:
        selected["bundled"] = version
    return commit_selection(folder, selected, token)


def change_capture(folder, selected, action, token):
    captures = selected["captures"] = live_captures(folder, selected)
    if token not in captures:
        return None
    if action == "capture-ack":
        del captures[token]
    else:
        captures[token]["held"] = action == "capture-hold"
    return commit_selection(folder, selected, token)["capture"]


def migrate(root, key):
    folder, legacy = root / key, root / (".flat-" + key)
    if not legacy.exists():
        if not (folder / "manifest.json").is_file():
            return
        payload_manifest(folder, key)
        folder.rename(legacy)
    folder.mkdir(exist_ok=True)
    migrate_payload(folder, legacy)


def migrate_payload(folder, legacy):
    selected = selection(folder)
    if legacy.exists():
        version = payload_manifest(legacy, folder.name)["version"]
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
        payload_manifest(target, folder.name, version)
        if selected["active"] is None:
            select_version(folder, selected, version)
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
        manifest = stage_payload(folder, shipped, selected)
        select_staged(folder, selected, manifest["version"], bundled=True)


def unmodified_wallpaper_copy(folder):
    try:
        if folder.is_symlink() or not folder.is_dir():
            return False
        payload = folder
        if (folder / SELECTION).exists():
            paths = {path.name: path for path in folder.iterdir()}
            if (set(paths) - {SELECTION, "1.0.0", "data"} or paths[SELECTION].is_symlink()
                    or not paths[SELECTION].is_file()):
                return False
            selected = selection(folder)
            if (selected["active"] != "1.0.0" or selected["previous"] is not None
                    or selected.get("bundled", "1.0.0") != "1.0.0" or selected.get("captures")
                    or selected.get("activationId", 1) != 1
                    or set(selected) - {"active", "previous", "bundled", "captures", "activationId"}):
                return False
            if "data" in paths and (paths["data"].is_symlink() or not paths["data"].is_dir()
                                    or any(paths["data"].iterdir())):
                return False
            payload = folder / "1.0.0"
        if payload.is_symlink() or not payload.is_dir():
            return False
        files = {path.name: path for path in payload.iterdir()}
        return files.keys() == LEGACY_WALLPAPER_HASHES.keys() and all(
            path.is_file() and not path.is_symlink() and sha256(path.read_bytes()).hexdigest() == LEGACY_WALLPAPER_HASHES[name]
            for name, path in files.items()
        )
    except (OSError, ValueError):
        return False


def seed_local_disk(root, source_hash, builtin):
    folder = root / f"{source_hash}:local-disk"
    backup = folder.with_name(".flat-" + folder.name)
    if folder.is_symlink() or backup.exists() or backup.is_symlink():
        return False
    with install_transaction(folder):
        if (folder / "manifest.json").exists():
            return False
        selected = selection(folder)
        if selected["active"] is not None:
            # The prior attempt may have published the payload but not its
            # registry entry. Do not adopt an unrelated orphaned install.
            if selected.get("bundled") != selected["active"]:
                return False
            admitted_manifest(version_path(folder, selected["active"]), folder.name, selected["active"])
            return True
        if (folder / SELECTION).exists():
            return False
        folder.mkdir(exist_ok=True)
        manifest = stage_payload(folder, builtin / "local-disk", selected)
        select_staged(folder, selected, manifest["version"], bundled=True)
        return True


def migrate_wallpapers(root, folder, builtin, cache_path, old_keys, settings=(), home=None, seed_disk=False):
    new_hash, _, new_id = folder.name.partition(":")
    if not re.fullmatch(r"[a-f0-9]{6}", new_hash) or new_id != "builtin-wallpapers" or any(
        key != f"{new_hash}:atmosphera-wallpapers" for key in old_keys
    ):
        raise ValueError("Invalid built-in wallpaper migration keys")
    if unsupported_wallpaper_row(folder) is not None:
        raise ValueError(LEGACY_WALLPAPER_PACK)
    old = {root / key for key in old_keys}
    root.mkdir(parents=True, exist_ok=True)
    local_disk_seeded = seed_disk and seed_local_disk(root, new_hash, builtin)
    with install_transaction(folder):
        preserved = set()
        for path in sorted(old):
            backup = path.with_name(".flat-" + path.name)
            if (backup.exists() or backup.is_symlink() or path.is_symlink()
                    or (path.exists() and not unmodified_wallpaper_copy(path))):
                preserved.add(path)
        retired = old - preserved
        folder.mkdir(exist_ok=True)
        selected = selection(folder)
        if selected["active"] is None:
            manifest = stage_payload(folder, builtin / "builtin-wallpapers", selected)
            receipt = select_staged(folder, selected, manifest["version"], bundled=True)
        else:
            receipt = row(folder, selected)
        payload = version_path(folder, receipt["manifest"]["version"])
        admitted_manifest(payload, folder.name, payload.name)
        changed_settings = []
        if retired:
            def rewrite_references(value):
                return rewrite_builtin_wallpaper_paths(value, retired, payload, home=home)

            changed_settings = [[path, rewritten] for path, value in settings
                                if (rewritten := rewrite_references(value)) != value]
            pending = []
            for path, chooser in ((cache_path, False), (cache_path.with_name("filechooser.json"), True)):
                try:
                    document = read_json(path)
                except FileNotFoundError:
                    continue
                rewritten = retarget_chooser_profile(document, rewrite_references) if chooser else rewrite_references(document)
                if rewritten != document:
                    pending.append((path, rewritten))
            for path, rewritten in pending:
                publish_wallpaper_cache(path, rewritten)
        # Only the registry entry retires. An unindexed historical template
        # output can still refer to these exact paths indefinitely.
        return {"retired": sorted(path.name for path in retired), "preserved": sorted(path.name for path in preserved),
                **({"localDiskSeeded": local_disk_seeded} if seed_disk else {}),
                "settings": changed_settings}


def install_keys(root):
    if not root.is_dir():
        return set()
    folders = {path.name for path in root.iterdir() if path.is_dir() and KEY.fullmatch(path.name)}
    backups = {path.name[6:] for path in root.glob(".flat-*") if KEY.fullmatch(path.name[6:])}
    return folders | backups


def protected_migration_keys(root):
    """Old shell migrations may not touch unsupported or unreadable installs."""
    protected = []
    for key in sorted(install_keys(root)):
        try:
            if unsupported_wallpaper_row(root / key) is not None:
                protected.append(key)
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"Leaving unreadable plugin {key} out of legacy migrations: {error}", file=sys.stderr)
            protected.append(key)
    return protected


def scan(root, builtin, keys, cold, preserved=(), retired=()):
    output = {}
    for key in sorted(install_keys(root).difference(retired)):
        folder = root / key
        prepare = cold and key not in preserved
        try:
            unsupported = unsupported_wallpaper_row(folder)
            if unsupported is not None:
                output[key] = unsupported
                continue
            if not cold and not folder.is_dir():
                continue
            with (nullcontext() if key in preserved else install_transaction(folder)):
                if prepare:
                    try:
                        migrate(root, key)
                    except (OSError, ValueError, RuntimeError) as error:
                        print(f"Could not prepare plugin {key}: {error}", file=sys.stderr)
                if prepare and key in keys:
                    selected = selection(folder)
                    if selected["active"]:
                        try:
                            refresh_bundled(folder, builtin, selected)
                        except (OSError, ValueError, RuntimeError) as error:
                            print(f"Could not refresh bundled plugin {key}: {error}", file=sys.stderr)
                selected = selection(folder)
                item = row(folder, selected)
                if item["manifest"] or (folder / SELECTION).is_file():
                    output[key] = item
                if prepare:
                    if expire_captures(folder, selected):
                        publish(folder, selected)
                    collect(folder, selected)
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"Could not read plugin {key}: {error}", file=sys.stderr)
    return output


def main(action, directory, *args, migration_input=None):
    root = Path(directory)
    if action == "catalog":
        with acquired_source(args[0], "registry.json") as catalog:
            return read_json(catalog)
    if action == "protected-migration-keys":
        return protected_migration_keys(root)
    if action in ("scan", "bootstrap"):
        preserved = {arg.removeprefix("--preserve=") for arg in args[1:] if arg.startswith("--preserve=")}
        retired = {arg.removeprefix("--retired=") for arg in args[1:] if arg.startswith("--retired=")}
        return scan(root, args[0], args[1:], action == "bootstrap", preserved, retired)
    key, *args = args
    if not KEY.fullmatch(key):
        raise ValueError(f"Invalid install key: {key}")
    folder = root / key
    if action == "migrate-wallpapers":
        data = {} if migration_input is None else migration_input
        return migrate_wallpapers(root, folder, Path(args[0]), Path(args[1]), args[2:],
                                  data.get("settings", []), data.get("home"), data.get("seedLocalDisk") is True)
    if unsupported_wallpaper_row(folder) is not None:
        raise ValueError(LEGACY_WALLPAPER_PACK)
    if action in ("seed", "stage"):
        root.mkdir(parents=True, exist_ok=True)
        # Source acquisition does not touch installed state and must not hold
        # up activation or capture acknowledgements while a clone is in flight.
        with acquired_source(args[0], key.split(":")[-1], root) as payload, install_transaction(folder):
            folder.mkdir(exist_ok=True)
            if action == "seed" and ((folder / SELECTION).exists() or (folder / "manifest.json").exists()):
                return None
            selected = selection(folder)
            manifest = stage_payload(folder, payload, selected)
            if action == "stage":
                return manifest
            return select_staged(folder, selected, manifest["version"], bundled=True)
    if action == "ensure-data":
        return ensure_data(folder)
    if action == "remove":
        return remove(folder)
    with install_transaction(folder):
        selected = selection(folder)
        if action == "activate":
            return select_staged(folder, selected, args[0], bundled=args[1] == "builtin", capture=args[2:])
        if action == "read":
            receipt = row(folder, selected)
            if args:
                expire_captures(folder, selected)
                receipt["capture"] = capture_receipt(folder, selected, args[0])
            return receipt
        if action == "rollback":
            previous = selected["previous"]
            payload_manifest(version_path(folder, previous), key, previous)
            token = select_version(folder, selected, previous, args)
            return commit_selection(folder, selected, token)
        if action in ("capture-hold", "capture-release", "capture-ack"):
            return change_capture(folder, selected, action, args[0])
        raise ValueError(f"Unknown install operation: {action}")


if __name__ == "__main__":
    try:
        migration_input = json.load(sys.stdin) if sys.argv[1:2] == ["migrate-wallpapers"] else None
        print(json.dumps(main(*sys.argv[1:], migration_input=migration_input)))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
