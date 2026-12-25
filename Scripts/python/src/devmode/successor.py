"""Decide what a session switch will start, before the running shell is stopped."""

import os
import shutil
import sys

from .paths import SOURCE_DIR, absolute_path, installed_shell_dir, resolve_system_shell_dir


class SuccessorError(RuntimeError):
    pass


def require_entry(directory):
    entry = directory / "shell.qml"
    if not entry.is_file():
        raise SuccessorError(f"No shell.qml in {directory}")
    if not os.access(entry, os.R_OK):
        raise SuccessorError(f"Cannot read {entry}")


def resolve_successor(target, env=None):
    """How to start the target, and its directory.

    The installed shell is "managed": atmosphera-launch starts it, with Developer
    Mode when that is on. Any other directory is started as it is.
    """
    env = os.environ if env is None else env
    if shutil.which("qs", path=env.get("PATH")) is None:
        raise SuccessorError("qs (Quickshell) is not on PATH")
    if target == "atmosphera":
        directory = resolve_system_shell_dir(env, SOURCE_DIR)
        require_entry(directory)
        return "managed", directory
    directory = absolute_path(target)
    require_entry(directory)
    return ("managed" if directory == installed_shell_dir(env) else "direct"), directory


def main(argv):
    try:
        kind, directory = resolve_successor(argv[0])
    except (OSError, RuntimeError) as error:
        print(error, file=sys.stderr)
        return 1
    print(kind, directory)
    return 0
