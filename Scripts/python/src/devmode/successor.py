"""Decide what a session switch will start, before the running shell is stopped."""

import os
from pathlib import Path
import shutil
import sys

from .overlay import check_active_overlay
from .paths import SOURCE_DIR, absolute_path, devmode_paths, installed_shell_dir, resolve_system_shell_dir
from .state import load_intent


class SuccessorError(RuntimeError):
    pass


def require_entry(directory):
    entry = directory / "shell.qml"
    if not entry.is_file():
        raise SuccessorError(f"No shell.qml in {directory}")
    if not os.access(entry, os.R_OK):
        raise SuccessorError(f"Cannot read {entry}")


def typed_directory(target):
    """The folder that a typed path names.

    qs drops ".." from the text of a path, which is another folder after a
    link. So links are followed here, but only in a path that has "..".
    """
    directory = Path.cwd() / target
    return directory.resolve() if ".." in directory.parts else directory


def names_installed_shell(target, directory, installed):
    return installed is not None and absolute_path(target) == installed and directory.samefile(installed)


def managed_successor(directory, env):
    """The launcher would start Developer Mode's overlay, so it has to be over this shell."""
    paths = devmode_paths(env)
    if load_intent(paths)["enabled"]:
        check_active_overlay(paths, directory)
    return "managed", directory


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
        return managed_successor(directory, env)
    directory = typed_directory(target)
    require_entry(directory)
    installed = installed_shell_dir(env)
    if names_installed_shell(target, directory, installed):
        return managed_successor(installed, env)
    return "direct", directory


def main(argv):
    try:
        kind, directory = resolve_successor(argv[0])
    except (OSError, RuntimeError) as error:
        print(error, file=sys.stderr)
        return 1
    # The shell script drops line ends from the end of this, but not from before the period.
    print(f"{kind} {directory}.")
    return 0
