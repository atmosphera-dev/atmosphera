"""Atomic state records and the two DevMode lock scopes."""

from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
import tempfile


INTENT_DEFAULTS = {
    "enabled": False, "lowerDir": "", "systemVersion": "", "fileBaselines": {},
}
SAFEMODE_DEFAULTS = {
    "active": False, "reason": "", "errorText": "", "timestamp": "",
    "unconfirmedStarts": 0, "mountBusy": False, "lastReloadError": "", "lastActionError": "",
}


@contextmanager
def transaction(lock_file):
    lock_file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(lock_file, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def atomic_write_json(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.lexists(temporary):
            os.unlink(temporary)


def read_json_or_default(path, default):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return default.copy()
    if not isinstance(value, dict):
        return default.copy()
    if not default:
        return value
    return {key: value[key] if key in value and type(value[key]) is type(fallback)
            else fallback for key, fallback in default.items()}


def load_intent(paths):
    return read_json_or_default(paths.intent_file, {**INTENT_DEFAULTS, "fileBaselines": {}})


def save_intent(paths, intent):
    atomic_write_json(paths.intent_file, intent)


def load_safemode(paths):
    return read_json_or_default(paths.safemode_file, SAFEMODE_DEFAULTS)


def save_safemode(paths, record):
    atomic_write_json(paths.safemode_file, record)


def load_mount_info(paths):
    return read_json_or_default(paths.mount_file, {})


def save_mount_info(paths, info):
    atomic_write_json(paths.mount_file, info)


def clear_mount_info(paths):
    paths.mount_file.unlink(missing_ok=True)


def load_supervisor(paths):
    return read_json_or_default(paths.supervisor_file, {"pid": 0, "processStart": ""})


def save_supervisor(paths, identity):
    atomic_write_json(paths.supervisor_file, identity)


def clear_supervisor(paths):
    paths.supervisor_file.unlink(missing_ok=True)


def file_sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()
