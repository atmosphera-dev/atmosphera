"""Inspect and manage the upper layer without following override symlinks."""

from dataclasses import dataclass
from datetime import datetime, timezone
import difflib
import errno
import os
from pathlib import Path
import re
import shlex
import shutil
import stat
import subprocess
import sys
import time
import uuid

from .paths import (SOURCE_DIR, check_lower_writable_for_overlay, devmode_paths, read_version_file,
                    resolve_system_shell_dir)
from .state import (clear_mount_info, file_sha256, load_intent, load_mount_info, save_intent,
                    save_mount_info, transaction)


OVERLAY_TYPE = "fuse.fuse-overlayfs"
MOUNT_UNIT = "atmosphera-devmode-mount.service"
MOUNT_HELPER = SOURCE_DIR / "Scripts/python/devmode-mount.py"
OPAQUE_MARKER = ".wh..wh..opq"
OPAQUE_XATTR = "user.fuseoverlayfs.opaque"
WHITEOUT_PREFIX = ".wh."


@dataclass(frozen=True)
class Mount:
    mount_point: Path
    fs_type: str
    source: str
    options: tuple[str, ...]
    mount_id: int


def unescape_mount_field(field):
    return re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), field)


def parse_mountinfo(path="/proc/self/mountinfo"):
    records = []
    with open(path, encoding="utf-8", errors="surrogateescape") as stream:
        for line in stream:
            fields = line.split()
            separator = fields.index("-", 6)
            records.append(Mount(Path(unescape_mount_field(fields[4])), fields[separator + 1],
                                 unescape_mount_field(fields[separator + 2]),
                                 tuple(fields[5].split(",")), int(fields[0])))
    return records


def mount_point(target):
    # Following the last component can fail with ENOTCONN on stale FUSE.
    return target.parent.resolve() / target.name


def find_mount_at(target, mountinfo_path="/proc/self/mountinfo"):
    point = mount_point(target)
    return next((entry for entry in reversed(parse_mountinfo(mountinfo_path))
                 if entry.mount_point == point), None)


def is_disconnected_mount(target):
    try:
        target.stat()
    except FileNotFoundError:
        return False
    except OSError as error:
        if error.errno == errno.ENOTCONN:
            return True
        raise
    return False


def is_owned_mount(mount, info):
    return (mount is not None and mount.fs_type == OVERLAY_TYPE
            and info.get("mountPoint") == str(mount.mount_point)
            and info.get("mountId", mount.mount_id) == mount.mount_id)


def validate_mount_paths(lower_dir, upper_dir, work_dir, merged_dir, mount_info=None):
    directories = (lower_dir, upper_dir, work_dir, merged_dir)
    resolved = (lower_dir.resolve(), *(mount_point(path) for path in directories[1:]))
    for index, (path, real_path) in enumerate(zip(directories, resolved)):
        if any(delimiter in str(candidate) for candidate in (path, real_path) for delimiter in ",:"):
            raise ValueError(f"Overlay directory contains a comma or colon: {path}")
        if any(other.is_relative_to(real_path) or real_path.is_relative_to(other)
               for other_index, other in enumerate(resolved) if other_index != index):
            raise ValueError(f"Overlay directories overlap: {path}")

    existing = find_mount_at(merged_dir)
    if existing and not is_owned_mount(existing, mount_info or {}):
        raise ValueError(f"Foreign mount at {merged_dir}; refusing to manage it.")
    for path in directories[1:]:
        # An owned disconnected mount prevents lstat; cleanup handles it first.
        if path == merged_dir and existing and is_disconnected_mount(path):
            continue
        try:
            mode = path.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISDIR(mode.st_mode) or mode.st_uid != os.getuid():
            raise ValueError(f"Overlay directory must be a user-owned directory, not a symlink: {path}")
    if not existing and merged_dir.exists() and any(merged_dir.iterdir()):
        raise ValueError(f"Overlay mountpoint is not empty: {merged_dir}")


def is_char_whiteout(st):
    return stat.S_ISCHR(st.st_mode) and os.major(st.st_rdev) == 0 and os.minor(st.st_rdev) == 0


def is_opaque_dir(directory):
    try:
        if os.getxattr(directory, OPAQUE_XATTR, follow_symlinks=False) == b"y":
            return True
    except OSError as error:
        if error.errno not in (errno.ENODATA, errno.ENOTSUP, errno.ENOENT):
            raise
    return os.path.lexists(directory / OPAQUE_MARKER)


def walk_upper(upper_dir):
    if upper_dir.is_symlink():
        raise ValueError(f"Upper layer is a symlink: {upper_dir}")
    for directory, subdirs, files in os.walk(upper_dir, followlinks=False):
        parent = Path(directory)
        for name in subdirs + files:
            if name != OPAQUE_MARKER:
                yield parent / name


def entry_kind(path, lower_dir, relative):
    mode = path.lstat()
    if path.name.startswith(WHITEOUT_PREFIX) and len(path.name) > len(WHITEOUT_PREFIX) and stat.S_ISREG(mode.st_mode):
        return "deleted", relative.with_name(path.name[len(WHITEOUT_PREFIX):])
    if is_char_whiteout(mode):
        return "deleted", relative
    if stat.S_ISDIR(mode.st_mode):
        return ("opaque-dir", relative) if is_opaque_dir(path) else (None, relative)
    if stat.S_ISREG(mode.st_mode) or stat.S_ISLNK(mode.st_mode):
        return ("modified" if os.path.lexists(lower_dir / relative) else "added"), relative
    return None, relative


def classify_upper_entries(upper_dir, lower_dir, file_baselines=None):
    baselines = file_baselines or {}
    entries = {}
    for path in walk_upper(upper_dir):
        try:
            kind, relative = entry_kind(path, lower_dir, path.relative_to(upper_dir))
            lower = lower_dir / relative
            if not kind or (kind == "opaque-dir" and not lower.is_dir()):
                continue
            if kind == "deleted" and not os.path.lexists(lower):
                continue
            key = relative.as_posix()
            changed = (key in baselines and lower.is_file() and not lower.is_symlink()
                       and baselines[key] != file_sha256(lower))
            entries[key] = dict(path=key, kind=kind, upstreamChanged=changed)
        except (FileNotFoundError, NotADirectoryError):
            # Editors may atomically rename an entry while status is walking.
            continue
    return [entries[key] for key in sorted(entries)]


def opaque_ancestors(upper_dir, lower_dir, relative):
    for parent in reversed(relative.parents):
        if (upper_dir / parent).is_dir() and (lower_dir / parent).is_dir() and is_opaque_dir(upper_dir / parent):
            yield parent


def copy_up_metadata_matches(upper, lower):
    if stat.S_IMODE(upper.lstat().st_mode) != stat.S_IMODE(lower.lstat().st_mode):
        return False
    upper_attrs = {name for name in os.listxattr(upper, follow_symlinks=False)
                   if not name.startswith("user.fuseoverlayfs.")}
    lower_attrs = {name for name in os.listxattr(lower, follow_symlinks=False)
                   if not name.startswith("user.fuseoverlayfs.")}
    if upper_attrs != lower_attrs or any(name.startswith("user.") for name in upper_attrs):
        return False
    return all(os.getxattr(upper, name, follow_symlinks=False)
               == os.getxattr(lower, name, follow_symlinks=False) for name in upper_attrs)


def prune_identical_copy_ups(upper_dir, lower_dir):
    pruned = []
    for entry in classify_upper_entries(upper_dir, lower_dir):
        if entry["kind"] != "modified":
            continue
        relative = Path(entry["path"])
        upper, lower = upper_dir / relative, lower_dir / relative
        if (upper.is_symlink() or lower.is_symlink() or not lower.is_file()
                or next(opaque_ancestors(upper_dir, lower_dir, relative), None) is not None):
            continue
        if copy_up_metadata_matches(upper, lower) and file_sha256(upper) == file_sha256(lower):
            upper.unlink()
            prune_empty_parents(upper.parent, upper_dir)
            pruned.append(entry["path"])
    return pruned


def sync_file_baselines(upper_dir, lower_dir, file_baselines):
    baselines = {}
    for entry in classify_upper_entries(upper_dir, lower_dir):
        key = entry["path"]
        lower = lower_dir / key
        if key in file_baselines:
            baselines[key] = file_baselines[key]
        elif lower.is_file() and not lower.is_symlink():
            baselines[key] = file_sha256(lower)
    return baselines


def validate_relative_path(value):
    path = Path(value)
    if path.is_absolute() or not path.parts or ".." in path.parts:
        raise ValueError(f"Expected a relative override path without '..': {value}")
    if any(part.startswith(WHITEOUT_PREFIX) for part in path.parts):
        raise ValueError(f"Path names internal overlay metadata: {value}")
    return path


def file_contents(path):
    if path.is_symlink():
        return os.fsencode(os.readlink(path))
    if path.is_file():
        return path.read_bytes()
    return b""


def diff_entry(upper_dir, lower_dir, path, kind):
    before = b"" if kind == "added" else file_contents(lower_dir / path)
    after = b"" if kind in {"deleted", "opaque-dir"} else file_contents(upper_dir / path)
    from_name = "/dev/null" if kind == "added" else f"a/{path}"
    to_name = "/dev/null" if kind == "deleted" else f"b/{path}"
    if kind == "opaque-dir":
        return f"Replaced directory {path} (inherited entries hidden)\n"
    try:
        if b"\0" in before or b"\0" in after:
            return f"Binary files {from_name} and {to_name} differ\n"
        old_lines = before.decode("utf-8").splitlines(keepends=True)
        new_lines = after.decode("utf-8").splitlines(keepends=True)
    except UnicodeDecodeError:
        return f"Binary files {from_name} and {to_name} differ\n"
    return "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
                   for line in difflib.unified_diff(old_lines, new_lines, from_name, to_name))


def unified_diff_for_overrides(upper_dir, lower_dir, target_rel=None):
    target = validate_relative_path(target_rel).as_posix() if target_rel is not None else None
    return "".join(diff_entry(upper_dir, lower_dir, item["path"], item["kind"])
                   for item in classify_upper_entries(upper_dir, lower_dir)
                   if target is None or item["path"] == target)


def remove_upper_entry(path):
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return
    if stat.S_ISDIR(mode):
        shutil.rmtree(path)
    else:
        path.unlink()


def prune_empty_parents(directory, upper_dir):
    while directory != upper_dir and not is_opaque_dir(directory):
        try:
            directory.rmdir()
        except OSError as error:
            if error.errno in (errno.ENOENT, errno.ENOTEMPTY):
                return
            raise
        directory = directory.parent


def fallback_whiteout(path):
    marker = path.with_name(WHITEOUT_PREFIX + path.name)
    return not marker.is_symlink() and marker.is_file()


def exposes_unrelated_entries(upper_dir, lower_dir, ancestor, relative):
    for lower in (lower_dir / ancestor).iterdir():
        child = ancestor / lower.name
        upper = upper_dir / child
        if child == relative or fallback_whiteout(upper):
            continue
        try:
            upper_mode = upper.lstat().st_mode
        except FileNotFoundError:
            upper_mode = None
        if upper_mode is not None:
            # Only two real directories merge. Files, symlinks, whiteouts,
            # and deeper opaque directories continue to shadow the lower entry.
            if not stat.S_ISDIR(upper_mode) or is_opaque_dir(upper):
                continue
        elif not relative.is_relative_to(child):
            return True
        # Descend through merged directories, including empty upper ones and
        # missing upper directories on the path to the requested entry.
        if stat.S_ISDIR(lower.lstat().st_mode) and exposes_unrelated_entries(
                upper_dir, lower_dir, child, relative):
            return True
    return False


def check_reset_path(upper_dir, lower_dir, rel_path):
    relative = validate_relative_path(rel_path)
    for parent in reversed(relative.parents):
        path = upper_dir / parent
        if parent != Path(".") and fallback_whiteout(path) and os.path.lexists(lower_dir / parent):
            raise ValueError(f"{relative} is hidden by a whiteout; use "
                             f"'atmosphera dev reset {parent}' to restore that directory.")
        if path.is_symlink() or (path.exists() and not path.is_dir()):
            raise ValueError(f"Override parent is not a directory: {parent}")
    opacity_to_remove = []
    if os.path.lexists(lower_dir / relative):
        for ancestor in opaque_ancestors(upper_dir, lower_dir, relative):
            if exposes_unrelated_entries(upper_dir, lower_dir, ancestor, relative):
                raise ValueError(f"{relative} is hidden by an opaque directory; use "
                                 f"'atmosphera dev reset {ancestor}' to restore that directory.")
            opacity_to_remove.append(upper_dir / ancestor)
    return relative, opacity_to_remove


def reset_upper_path(upper_dir, lower_dir, rel_path):
    relative, opacity_to_remove = check_reset_path(upper_dir, lower_dir, rel_path)
    target = upper_dir / relative
    remove_upper_entry(target)
    remove_upper_entry(target.with_name(WHITEOUT_PREFIX + target.name))
    for directory in opacity_to_remove:
        try:
            os.removexattr(directory, OPAQUE_XATTR, follow_symlinks=False)
        except OSError as error:
            if error.errno not in (errno.ENODATA, errno.ENOTSUP):
                raise
        (directory / OPAQUE_MARKER).unlink(missing_ok=True)
    prune_empty_parents(target.parent, upper_dir)


def reset_all_upper(upper_dir, work_dir):
    renamed = []
    created = []
    try:
        for directory in (upper_dir, work_dir):
            if directory.exists():
                backup = directory.with_name(f"{directory.name}.reset-{os.getpid()}")
                if os.path.lexists(backup):
                    raise FileExistsError(backup)
                directory.rename(backup)
                renamed.append((directory, backup))
            directory.mkdir(mode=0o700)
            created.append(directory)
    except OSError:
        for directory in reversed(created):
            directory.rmdir()
        for directory, backup in reversed(renamed):
            backup.rename(directory)
        raise
    for _, backup in renamed:
        shutil.rmtree(backup)


def build_mount_command(lower_dir, upper_dir, work_dir, merged_dir, uid, gid, foreground=True):
    options = f"lowerdir={lower_dir},upperdir={upper_dir},workdir={work_dir},squash_to_uid={uid},squash_to_gid={gid}"
    return ["fuse-overlayfs", *(["-f"] if foreground else []), "-o", options, str(merged_dir)]


def unmount_merged(merged_dir):
    result = subprocess.run(["fusermount3", "-u", str(merged_dir)], capture_output=True, text=True,
                            env={**os.environ, "LC_ALL": "C"}, timeout=5)
    error = result.stderr.strip() or result.stdout.strip()
    return result.returncode == 0, "Device or resource busy" in error, error


def fuse_available():
    return bool(shutil.which("fuse-overlayfs") and shutil.which("fusermount3"))


def require_overlay_supported(lower_dir):
    if not fuse_available():
        raise RuntimeError("DevMode requires fuse-overlayfs and fusermount3.")
    writable, reason = check_lower_writable_for_overlay(lower_dir)
    if not writable:
        raise RuntimeError(reason)


def systemctl(*args, timeout=30):
    return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, timeout=timeout)


def unit_load_state(unit):
    return systemctl("show", "-p", "LoadState", "--value", "--", unit).stdout.strip()


def systemd_available():
    return shutil.which("systemctl") is not None and systemctl("show-environment").returncode == 0


def systemd_matches_paths(paths, lower):
    result = systemctl("show-environment")
    if result.returncode:
        return False
    try:
        # systemctl renders assignments using shell quoting.
        env = dict(assignment.split("=", 1) for assignment in shlex.split(result.stdout))
        path_keys = ("HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_RUNTIME_DIR",
                     "ATMOSPHERA_SYSTEM_SHELL_DIR", "ATMOSPHERA_STATE_DIR")
        path_values = [env.get(key, "") for key in path_keys] + env.get("XDG_CONFIG_DIRS", "").split(":")
        if any(value and not Path(value).is_absolute() for value in path_values):
            return False  # A unit does not resolve relative paths in the caller's working directory.
        return (devmode_paths(env) == paths
                and resolve_system_shell_dir(env, fallback_script_dir=SOURCE_DIR) == lower)
    except (ValueError, RuntimeError):
        return False


def mount_environment(paths, lower):
    runtime = "" if paths.runtime_dir == paths.state_dir / "runtime" else str(paths.runtime_dir.parents[1])
    return dict(ATMOSPHERA_SYSTEM_SHELL_DIR=str(lower),
                ATMOSPHERA_STATE_DIR=str(paths.state_dir.parent),
                XDG_DATA_HOME=str(paths.root.parents[1]), XDG_RUNTIME_DIR=runtime)


def start_transient_mount(paths, lower):
    unit = f"atmosphera-devmode-mount-{uuid.uuid4().hex}.service"
    env = mount_environment(paths, lower)
    if "PATH" in os.environ:
        env["PATH"] = os.environ["PATH"]
    assignments = [f"--setenv={key}={value}" for key, value in env.items()]
    result = subprocess.run(["systemd-run", "--user", "--quiet", "--collect", f"--unit={unit}",
                             "--property=PartOf=graphical-session.target", "--property=TimeoutStopSec=5",
                             *assignments, sys.executable, "-B", MOUNT_HELPER, "--unit", unit],
                            capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"Could not start {unit}.")
    return unit


def mount_process_start(pid):
    if type(pid) is not int or pid < 1:
        return None
    try:
        fields = Path(f"/proc/{pid}/stat").read_text(errors="surrogateescape").rsplit(")", 1)[1].split()
        return fields[19] if fields[0] not in ("Z", "X") else None
    except FileNotFoundError:
        return None


def mount_process_alive(info):
    start = mount_process_start(info.get("pid"))
    return start is not None and start == info.get("processStart")


def installed_identity(lower):
    """What an upgrade, a reinstall and a downgrade each change, even under the same version text."""
    entry = (lower / "shell.qml").stat()
    return dict(version=read_version_file(lower), inode=entry.st_ino, changeTime=entry.st_ctime_ns)


def mount_fits_installed(info, lower):
    """Whether an overlay was mounted over the installed files as they are now.

    fuse-overlayfs keeps serving old folders and files after a change below it. A
    record without an identity was written by a version that did not check this.
    """
    return info.get("installed") == installed_identity(lower)


def prepare_mount(paths, unit=""):
    """Prepare the data once; the caller execs the daemon on the same PID."""
    lower = resolve_system_shell_dir(fallback_script_dir=SOURCE_DIR)
    require_overlay_supported(lower)
    with transaction(paths.lock_file):
        intent = load_intent(paths)
        if not intent["enabled"]:
            raise RuntimeError("DevMode is off; no overlay was mounted.")
        if os.path.lexists(paths.merged) and paths.merged.is_symlink():
            raise ValueError(f"Overlay mountpoint is a symlink: {paths.merged}")
        info = load_mount_info(paths)
        mount = find_mount_at(paths.merged)
        if mount:
            if not is_owned_mount(mount, info):
                raise RuntimeError(f"Foreign mount at {paths.merged}; refusing to manage it.")
            if not is_disconnected_mount(paths.merged):
                return None
            ok, _, error = unmount_merged(paths.merged)
            if not ok:
                raise RuntimeError(f"Cannot remove disconnected mount at {paths.merged}: {error}")
        if mount_process_alive(info):
            # A concurrent direct launcher is between metadata publication and exec.
            return None
        validate_mount_paths(lower, paths.upper, paths.work, paths.merged)
        for directory in (paths.upper, paths.work, paths.merged):
            directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        # Taken before mounting, so an update in between makes the mount outdated.
        installed = installed_identity(lower)
        prune_identical_copy_ups(paths.upper, lower)
        version = read_version_file(lower)
        intent.update(lowerDir=str(lower), systemVersion=version,
                      fileBaselines=sync_file_baselines(paths.upper, lower, intent["fileBaselines"]))
        save_intent(paths, intent)
        pid = os.getpid()
        save_mount_info(paths, dict(generation=uuid.uuid4().hex, pid=pid, unit=unit,
                                    processStart=mount_process_start(pid), lowerDir=str(lower),
                                    mergedDir=str(paths.merged), mountPoint=str(mount_point(paths.merged)),
                                    mountedAt=datetime.now(timezone.utc).isoformat(), systemVersion=version,
                                    installed=installed))
    return build_mount_command(lower, paths.upper, paths.work, paths.merged, os.getuid(), os.getgid())


def cleanup_stale_mount(paths):
    """ExecStopPost runs after service exit; it must leave a live mount alone."""
    with transaction(paths.lock_file):
        info = load_mount_info(paths)
        mount = find_mount_at(paths.merged)
        if mount:
            if not is_owned_mount(mount, info) or mount_process_alive(info):
                return
            ok, _, error = unmount_merged(paths.merged)
            if not ok:
                raise RuntimeError(f"Cannot clean up stale DevMode mount at {paths.merged}: {error}")
        if not mount_process_alive(info):
            clear_mount_info(paths)


def require_same_lower(info, lower):
    if info.get("lowerDir") != str(lower):
        raise RuntimeError("DevMode is mounted over a different system shell. Turn it off before switching.")


def check_active_overlay(paths, lower):
    """Fail if a mounted or starting overlay can't be used for this system shell. Changes nothing."""
    info = load_mount_info(paths)
    if mount_process_alive(info):
        require_same_lower(info, lower)


def ready_mount(paths, lower):
    with transaction(paths.lock_file):
        info = load_mount_info(paths)
        mount = find_mount_at(paths.merged)
        if mount and not is_owned_mount(mount, info):
            raise RuntimeError(f"Foreign mount at {paths.merged}; refusing to use it.")
        if not (mount and mount_process_alive(info) and not is_disconnected_mount(paths.merged)):
            return False
        require_same_lower(info, lower)
        if not mount_fits_installed(info, lower):
            return False
        if not (paths.merged / "shell.qml").is_file():
            raise RuntimeError(f"The overlay does not contain {paths.merged / 'shell.qml'}.")
        if info.get("mountId") != mount.mount_id:
            save_mount_info(paths, {**info, "mountId": mount.mount_id})
        return True


def stop_starting_mount(paths, unit, process):
    if unit:
        stopped = systemctl("stop", unit)
        # A failed transient worker may already have been collected.
        if stopped.returncode and unit_load_state(unit) != "not-found":
            raise RuntimeError(stopped.stderr.strip() or f"Could not stop {unit}.")
    elif process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    cleanup_stale_mount(paths)


def remove_outdated_mount(paths, lower, manager):
    with transaction(paths.lock_file):
        info = load_mount_info(paths)
        mounted = find_mount_at(paths.merged) is not None and mount_process_alive(info)
    if not mounted or mount_fits_installed(info, lower):
        return
    ok, busy, error = stop_mount_best_effort(paths, manager)
    if busy:
        raise RuntimeError("Atmosphera was updated, but Developer Mode still shows the files from before the update, "
                           f"because a program uses {paths.merged}. Close editors and terminals in that folder, "
                           f"then turn on Developer Mode again. Your edits are saved.\n{error}")
    if not ok:
        raise RuntimeError(f"Atmosphera was updated, but the old overlay could not be unmounted: {error}")


def ensure_mount_active(paths, lower, manager):
    if ready_mount(paths, lower):
        return
    require_overlay_supported(lower)
    remove_outdated_mount(paths, lower, manager)
    process = None
    unit = ""
    log = paths.runtime_dir / "mount.log"
    if manager and systemd_matches_paths(paths, lower) and unit_load_state(MOUNT_UNIT) == "loaded":
        unit = MOUNT_UNIT
        started = systemctl("start", unit)
        if started.returncode:
            raise RuntimeError(started.stderr.strip() or f"Could not start {unit}.")
    elif manager:
        unit = start_transient_mount(paths, lower)
    else:
        paths.runtime_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        with log.open("wb") as stream:
            process = subprocess.Popen(
                [sys.executable, "-B", MOUNT_HELPER], env={**os.environ, **mount_environment(paths, lower)},
                start_new_session=True, stdin=subprocess.DEVNULL, stdout=stream, stderr=stream)
    deadline = time.monotonic() + 10
    ready = False
    try:
        while time.monotonic() < deadline:
            ready = ready_mount(paths, lower)
            if ready:
                return
            if process is not None and process.poll() not in (None, 0):
                break
            if unit and systemctl("is-failed", "--quiet", unit).returncode == 0:
                break
            time.sleep(0.1)
    finally:
        if not ready:
            stop_starting_mount(paths, unit, process)
    if unit:
        journal = subprocess.run(["journalctl", "--user", "-u", unit, "-n", "8",
                                  "--no-pager", "-o", "cat"], capture_output=True, text=True, timeout=5)
        details = journal.stdout.strip()
    else:
        details = log.read_text(encoding="utf-8", errors="replace").strip()
    raise RuntimeError(f"DevMode overlay did not become ready at {paths.merged}.\n{details}".strip())


def stop_mount_best_effort(paths, manager):
    # Unmount while fuse-overlayfs is alive. A busy mount retains both the
    # foreground daemon and its ownership record.
    with transaction(paths.lock_file):
        info = load_mount_info(paths)
        mount = find_mount_at(paths.merged)
        if mount and not is_owned_mount(mount, info):
            return False, False, f"Foreign mount at {paths.merged}; leaving it alone."
        if mount:
            ok, busy, error = unmount_merged(paths.merged)
            if not ok:
                return ok, busy, error
        elif mount_process_alive(info):
            return False, False, "DevMode mount is still starting."
    if info:
        # Missing unit means a record from before the mount routes diverged.
        unit = info.get("unit", MOUNT_UNIT) if manager else ""
        deadline = time.monotonic() + 5
        while (remaining := deadline - time.monotonic()) > 0:
            if unit:
                try:
                    state = systemctl("show", "-p", "ActiveState", "--value", "--", unit,
                                      timeout=max(1.0, remaining))
                except subprocess.TimeoutExpired:
                    return False, False, f"Timed out checking whether {unit} stopped after unmount."
                if state.stdout.strip() not in {"inactive", "failed"}:
                    time.sleep(0.1)
                    continue
            if not mount_process_alive(info):
                break
            time.sleep(0.1)
        else:
            return False, False, f"{unit or 'The DevMode mount worker'} did not stop after unmount."
    with transaction(paths.lock_file):
        if info.get("generation") == load_mount_info(paths).get("generation"):
            clear_mount_info(paths)
    return True, False, ""
