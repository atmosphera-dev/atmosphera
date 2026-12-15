#!/usr/bin/env python3
"""Run legacy Settings effects under one durable, state-directory ledger."""

import errno
import fcntl
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import NamedTemporaryFile


ACTIONS = {
    36: "clear-emoji-usage",
    44: "create-legacy-pam",
    46: "remove-legacy-pam",
    47: "clear-network-stats",
    49: "clear-launcher-usage",
    56: "migrate-color-schemes",
}
GENERATED_PAM = (
    b"#auth sufficient pam_fprintd.so max-tries=1\n"
    b"# only uncomment this if you have a fingerprint reader\n"
    b"auth required pam_unix.so\n",
    b"auth sufficient pam_fprintd.so timeout=-1\n"
    b"auth sufficient /run/current-system/sw/lib/security/pam_fprintd.so timeout=-1 # for NixOS\n"
    b"auth required pam_unix.so\n",
)
LEDGER = "migration-effects.json"
FILE_FLAGS = os.O_NOFOLLOW | os.O_NONBLOCK


def read_request(request):
    if not isinstance(request, dict) or not isinstance(request.get("effects"), list):
        raise ValueError("Expected migration effects request")
    paths = []
    for key in ("stateDir", "configDir", "cacheDir"):
        value = request.get(key)
        if not isinstance(value, str) or "\0" in value or not Path(value).is_absolute():
            raise ValueError(f"Expected absolute {key}")
        paths.append(Path(value))
    effects = {}
    for effect in request["effects"]:
        if not isinstance(effect, dict):
            raise ValueError("Expected migration effect object")
        version = effect.get("version")
        if (type(version) is not int or version not in ACTIONS
                or effect.get("action") != ACTIONS[version]
                or effect.get("effectId") != f"settings-migration-{version}"):
            raise ValueError("Unknown migration effect")
        effects[version] = effect["effectId"]
    return *paths, sorted(effects.items())


def open_regular(path, flags):
    try:
        fd = os.open(path, flags | FILE_FLAGS, 0o600)
    except OSError as error:
        if error.errno == errno.ELOOP:
            raise ValueError(f"Refusing symlink at {path}") from error
        raise
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise ValueError(f"Expected regular file at {path}")
    return os.fdopen(fd, "r+b" if flags & os.O_RDWR else "rb")


def read_ledger(state):
    try:
        with open_regular(state / LEDGER, os.O_RDONLY) as stream:
            ledger = json.load(stream)
    except FileNotFoundError:
        return []
    completed = ledger.get("completed") if isinstance(ledger, dict) else None
    if not isinstance(completed, list) or any(not isinstance(effect, str) or not effect for effect in completed):
        raise ValueError("Invalid migration effects ledger")
    return completed


def write_ledger(state, completed):
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=state, prefix=".migration-effects-",
                            delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump({"completed": completed}, stream)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temporary, state / LEDGER)
            directory = os.open(state, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            temporary.unlink(missing_ok=True)


def unlink_regular(name, *, directory=None, expected=None):
    try:
        before = os.stat(name, dir_fd=directory, follow_symlinks=False)
        if not stat.S_ISREG(before.st_mode):
            return
        if expected is not None:
            fd = os.open(name, os.O_RDONLY | FILE_FLAGS, dir_fd=directory)
            with os.fdopen(fd, "rb") as stream:
                if (not os.path.samestat(before, os.fstat(fd))
                        or stream.read(max(map(len, expected)) + 1) not in expected):
                    return
            if not os.path.samestat(before, os.stat(name, dir_fd=directory, follow_symlinks=False)):
                return
        os.unlink(name, dir_fd=directory)
    except FileNotFoundError:
        pass


def remove_pam(config):
    try:
        parent = os.open(config, os.O_RDONLY | os.O_DIRECTORY)
    except FileNotFoundError:
        return
    try:
        try:
            pam = os.open("pam", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        except (FileNotFoundError, NotADirectoryError):
            return
        try:
            unlink_regular("password.conf", directory=pam, expected=GENERATED_PAM)
            try:
                current = os.stat("pam", dir_fd=parent, follow_symlinks=False)
                if os.path.samestat(current, os.fstat(pam)):
                    os.rmdir("pam", dir_fd=parent)
            except OSError as error:
                if error.errno not in (errno.ENOENT, errno.ENOTEMPTY, errno.EEXIST):
                    raise
        finally:
            os.close(pam)
    finally:
        os.close(parent)


def run_effect(version, config, cache):
    match version:
        case 36 | 44:
            # Emoji usage is current data; the old PAM generator is obsolete.
            return
        case 46:
            remove_pam(config)
        case 47:
            unlink_regular(cache / "network_stats.json")
        case 49:
            unlink_regular(cache / "launcher_app_usage.json")
        case 56:
            script = Path(__file__).resolve().parents[1] / "theming/migrate-colorschemes.py"
            subprocess.run([sys.executable, "-B", str(script), str(config)], check=True,
                           timeout=60, stdout=sys.stderr)


def apply_effects(state, config, cache, effects, outcomes):
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open_regular(state / ".migration-effects.lock", os.O_CREAT | os.O_RDWR) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        completed = read_ledger(state)
        for version, effect_id in effects:
            outcome = {"effectId": effect_id, "status": "already-completed"}
            if effect_id not in completed:
                try:
                    run_effect(version, config, cache)
                    updated = [*completed, effect_id]
                    write_ledger(state, updated)
                    completed = updated
                    outcome["status"] = "completed"
                except (OSError, subprocess.SubprocessError) as error:
                    outcome.update(status="retry", error=str(error))
            outcomes.append(outcome)
    return "retry" if any(row["status"] == "retry" for row in outcomes) else "complete"


def main():
    outcomes = []
    response = {"effects": outcomes}
    try:
        state, config, cache, effects = read_request(json.load(sys.stdin))
        status = apply_effects(state, config, cache, effects, outcomes)
    except ValueError as error:
        status = "invalid"
        response["error"] = str(error)
    except OSError as error:
        status = "retry"
        response["error"] = str(error)
    response["status"] = status
    print(json.dumps(response))
    return {"complete": 0, "retry": 1, "invalid": 2}[status]


if __name__ == "__main__":
    sys.exit(main())
