#!/usr/bin/env python3
"""Disk operations for installed plugin versions and per-plugin data."""
from contextlib import contextmanager, redirect_stderr
import fcntl
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import traceback
from urllib.parse import urlsplit


VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
KEY = re.compile(r"(?:(?:[a-f0-9]{6}|builtin):)?[a-zA-Z0-9_-]+")
SELECTION = ".versions.json"
STAGE = ".stage"
RETAINED_STAGE = ".stage-retained"
FILE_ENTRIES = {
    "main", "barWidget", "desktopWidget", "controlCenterWidget", "launcherProvider",
    "lockScreen", "panel", "settings", "desktopWidgetSettings", "icons",
}
ACTIONS = {"activate", "bootstrap", "capture-ack", "capture-hold", "capture-release",
           "catalog", "ensure-data", "read", "remove", "rollback", "scan", "seed", "stage"}


class StoreFailure(ValueError):
    def __init__(self, code, detail, phase=None):
        super().__init__(detail)
        self.code = code
        self.phase = phase


def run_source_git(command, env, timeout):
    try:
        subprocess.run(command, env=env, check=True, timeout=timeout, stdout=subprocess.DEVNULL,
                       stderr=subprocess.PIPE, text=True, errors="replace")
    except subprocess.TimeoutExpired as error:
        raise StoreFailure("source-stalled", str(error), "acquire") from error
    except subprocess.CalledProcessError as error:
        raise StoreFailure("source-unreachable", error.stderr.strip() or str(error), "acquire") from error
    except FileNotFoundError as error:
        raise StoreFailure("internal", str(error), "acquire") from error


def read_json(file):
    return json.loads(file.read_text(encoding="utf-8"))


def payload_manifest(path, key, version=None):
    try:
        manifest = read_json(path / "manifest.json")
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError, ValueError) as error:
        raise StoreFailure("payload-invalid", str(error)) from error
    if not isinstance(manifest, dict) or manifest.get("id") != key.split(":")[-1]:
        raise StoreFailure("payload-invalid", f"Manifest ID does not match {key}")
    actual = manifest.get("version")
    if not isinstance(actual, str) or not VERSION.fullmatch(actual):
        raise StoreFailure("payload-invalid", f"Invalid manifest version for {key}: {actual}")
    if version not in (None, actual):
        raise StoreFailure("version-mismatch", f"Expected {version} for {key}, found {actual}")
    if any(not manifest.get(field) for field in ("name", "author", "description")) or not isinstance(manifest.get("entryPoints"), dict):
        raise StoreFailure("payload-invalid", f"Incomplete manifest for {key}")
    return manifest


def admitted_manifest(path, key, version=None):
    manifest = payload_manifest(path, key, version)
    root = path.resolve()
    for entry, relative in manifest["entryPoints"].items():
        if entry not in FILE_ENTRIES and entry != "wallpapers":
            continue  # Unknown entry points belong to newer/different shells.
        expected = "directory" if entry == "wallpapers" else "file"
        if not isinstance(relative, str) or not relative.strip() or "\x00" in relative:
            raise StoreFailure("payload-invalid", f"{key}: {entry} must name a relative {expected}")
        target = Path(relative)
        if target.is_absolute() or ".." in target.parts:
            raise StoreFailure("payload-invalid", f"{key}: {entry} must name a relative {expected} inside its version")
        target = root / target
        if not target.resolve().is_relative_to(root) or not (target.is_dir() if entry == "wallpapers" else target.is_file()):
            raise StoreFailure("payload-invalid", f"{key}: {entry} is not a {expected} inside its version: {relative}")
    return manifest


@contextmanager
def acquired_source(source, entry, scratch_root=None):
    if not source or not source.strip():
        raise StoreFailure("source-rejected", "Missing URL for plugin source", "acquire")
    if source.startswith("file://"):
        # This is the shell's literal local-path spelling, not URI decoding.
        path = Path(source[7:])
        if not path.is_absolute() or not path.is_dir():
            raise StoreFailure("source-rejected", "Missing URL or invalid local plugin source directory", "acquire")
        yield path / entry
        return
    source = source.strip()
    if any(ord(char) < 32 or ord(char) == 127 for char in source):
        raise StoreFailure("source-rejected", "Invalid plugin source URL", "acquire")
    if "://" in source:
        try:
            url = urlsplit(source)
            valid = url.scheme in ("https", "http", "ssh", "git", "git+ssh", "ssh+git") and bool(url.hostname and url.path)
        except ValueError as error:
            raise StoreFailure("source-rejected", str(error), "acquire") from error
    else:
        # Git supports scp-like SSH syntax and on-disk repositories as well.
        valid = not source.startswith("-") and (
            Path(source).is_dir() or re.fullmatch(r"(?:[^\s/@:]+@)?(?:[^\s/:]+|\[[0-9a-fA-F:]+\]):[^:].*", source))
    if not valid:
        raise StoreFailure("source-rejected", "Unsupported plugin source URL", "acquire")
    with tempfile.TemporaryDirectory(dir=scratch_root, prefix=".plugin-source-") as scratch:
        repo = Path(scratch) / "repo"
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
        run_source_git(["git", "-c", "protocol.allow=never", "-c", "protocol.file.allow=always", "-c", "protocol.http.allow=always",
                        "-c", "protocol.https.allow=always", "-c", "protocol.ssh.allow=always", "-c", "protocol.git.allow=always",
                        "clone", "--filter=blob:none", "--sparse", "--depth=1", "--quiet", "--", source, repo],
                       env, 45)
        if entry != "registry.json":
            run_source_git(["git", "-C", repo, "sparse-checkout", "set", "--", entry], env, 30)
        yield repo / entry


def read_catalog(catalog):
    try:
        data = read_json(catalog)
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError, ValueError) as error:
        raise StoreFailure("catalog-invalid", str(error), "catalog") from error
    if not isinstance(data, dict) or not isinstance(data.get("plugins"), list):
        raise StoreFailure("catalog-invalid", "Catalog must have a plugins array", "catalog")
    ids = set()
    for plugin in data["plugins"]:
        if (not isinstance(plugin, dict) or not isinstance(plugin.get("id"), str)
                or not re.fullmatch(r"[a-zA-Z0-9_-]+", plugin["id"])
                or not isinstance(plugin.get("version"), str) or plugin["id"] in ids):
            raise StoreFailure("catalog-invalid", "Invalid or duplicate plugin in catalog", "catalog")
        ids.add(plugin["id"])
    return data


def version_path(folder, version):
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise StoreFailure("selection-conflict", f"Invalid version in selection for {folder.name}")
    path = folder / version
    if path.is_symlink():
        raise StoreFailure("selection-conflict", f"Version directory is not an owned copy: {path}")
    return path


def selection(folder):
    try:
        data = read_json(folder / SELECTION)
    except FileNotFoundError:
        return {"active": None, "previous": None}
    except ValueError as error:
        raise StoreFailure("selection-conflict", str(error)) from error
    if not isinstance(data, dict) or not {"active", "previous"} <= data.keys():
        raise StoreFailure("selection-conflict", f"Invalid selection for {folder.name}")
    for field in ("active", "previous", "bundled"):
        if data.get(field) is not None:
            version_path(folder, data[field])
    if "cleanupPending" in data and (data["cleanupPending"] is not True or data["active"] is not None or data["previous"] is not None):
        raise StoreFailure("selection-conflict", f"Invalid pending uninstall for {folder.name}")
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
            raise StoreFailure("filesystem", f"Install lock is not a regular file: {lock}")
        fcntl.flock(fd, fcntl.LOCK_EX)
        if folder.is_symlink():
            raise StoreFailure("filesystem", f"Install key is not an owned directory: {folder.name}")
        yield
    finally:
        os.close(fd)


def ensure_data(folder):
    with install_transaction(folder):
        data = folder / "data"
        if selection(folder)["active"] is None:
            raise StoreFailure("selection-conflict", f"No installed version for {folder.name}")
        if data.is_symlink():
            raise StoreFailure("filesystem", f"Plugin data directory is not an owned directory: {data}")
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
        del selected["cleanupPending"]
        publish(folder, selected)
    except OSError as err:
        raise StoreFailure("cleanup-pending", f"Could not complete removal of {data}: {err}") from err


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
                raise StoreFailure("payload-invalid", f"Plugin resource symlink escapes its version: {file.relative_to(target)}")
        manifest = admitted_manifest(target, folder.name, version)
        target.rename(staged)
        return manifest


def select_version(folder, selected, version, capture=()):
    token = None
    if capture:
        token, raw_pid, old, new = capture
        if (selected["active"], version) != (old, new) or old == new:
            raise StoreFailure("selection-conflict", "Installed selection changed after update claim")
        pid = int(raw_pid)
        start = process_start(pid)
        if start is None:
            raise StoreFailure("selection-conflict", "Update claim belongs to an exited shell")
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
            raise StoreFailure("selection-conflict", f"Version selection changed after staging: {folder.name} {version}")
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
            with install_transaction(folder):
                if cold:
                    try:
                        migrate(root, key)
                    except (OSError, ValueError, RuntimeError) as error:
                        print(f"Could not prepare plugin {key}: {error}", file=sys.stderr)
                if cold and key in keys:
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
                if cold:
                    if expire_captures(folder, selected):
                        publish(folder, selected)
                    collect(folder, selected)
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"Could not read plugin {key}: {error}", file=sys.stderr)
    return output


def main(action, directory, *args):
    root = Path(directory)
    if action == "catalog":
        with acquired_source(args[0], "registry.json") as catalog:
            return read_catalog(catalog)
    if action in ("scan", "bootstrap"):
        return scan(root, args[0], args[1:], action == "bootstrap")
    key, *args = args
    if not KEY.fullmatch(key):
        raise StoreFailure("payload-invalid", f"Invalid install key: {key}")
    folder = root / key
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
        raise AssertionError(f"Unhandled store action: {action}")


def worker_outcome(argv):
    diagnostics = io.StringIO()
    phase = argv[0] if argv and argv[0] in ACTIONS else "dispatch"
    result = {"v": 1, "ok": False, "code": "internal", "phase": phase}
    try:
        if phase == "dispatch":
            raise StoreFailure("internal", "Unknown or missing store action")
        with redirect_stderr(diagnostics):
            value = main(*argv)
    except StoreFailure as error:
        result.update(code=error.code, phase=error.phase or phase)
        print(str(error), file=diagnostics)
    except OSError as error:
        result["code"] = "filesystem"
        print(str(error), file=diagnostics)
    except Exception:
        traceback.print_exc(file=diagnostics)
    else:
        result.update(ok=True, code="ok", value=value)
    result["detail"] = diagnostics.getvalue().rstrip()
    return result


def cli(argv):
    outcome = worker_outcome(argv)
    print(json.dumps(outcome))
    return 0 if outcome["ok"] else 1


if __name__ == "__main__":
    sys.exit(cli(sys.argv[1:]))
