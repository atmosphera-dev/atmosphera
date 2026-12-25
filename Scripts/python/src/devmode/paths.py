"""Locations shared by the DevMode controller, mount and launcher."""

from dataclasses import dataclass
import os
from pathlib import Path
import stat


SOURCE_DIR = Path(__file__).resolve().parents[4]


@dataclass(frozen=True)
class DevModePaths:
    root: Path
    upper: Path
    work: Path
    merged: Path
    state_dir: Path
    intent_file: Path
    safemode_file: Path
    runtime_dir: Path
    mount_file: Path
    supervisor_file: Path
    lock_file: Path
    op_lock_file: Path


def absolute_path(value):
    # Normalize dot and parent components without following install symlinks.
    return Path(os.path.abspath(value))


def xdg_data_home(env=None):
    env = os.environ if env is None else env
    home = Path(env["HOME"]) if env.get("HOME") else Path.home()
    return absolute_path(env.get("XDG_DATA_HOME") or home / ".local/share")


def xdg_state_home(env=None):
    env = os.environ if env is None else env
    home = Path(env["HOME"]) if env.get("HOME") else Path.home()
    return absolute_path(env.get("XDG_STATE_HOME") or home / ".local/state")


def xdg_runtime_dir(env=None):
    env = os.environ if env is None else env
    value = env.get("XDG_RUNTIME_DIR")
    return absolute_path(value) if value else None


def devmode_paths(env=None):
    env = os.environ if env is None else env
    root = xdg_data_home(env) / "atmosphera/devmode"
    state = absolute_path(env.get("ATMOSPHERA_STATE_DIR") or xdg_state_home(env) / "atmosphera") / "devmode"
    runtime_base = xdg_runtime_dir(env)
    runtime = runtime_base / "atmosphera/devmode" if runtime_base else state / "runtime"
    return DevModePaths(root, root / "upper", root / "work", root / "merged",
                        state, state / "intent.json", state / "safemode.json",
                        runtime, runtime / "mount.json", runtime / "supervisor.json", runtime / "lock",
                        runtime / "op.lock")


def first_shell_dir(candidates):
    return next((directory for directory in candidates if (directory / "shell.qml").is_file()), None)


def xdg_shell_dirs(env):
    return [absolute_path(entry) / "quickshell/atmosphera"
            for entry in (env.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":") if entry]


def installed_shell_dir(env=None):
    """The shell in the system configuration folders, or None."""
    return first_shell_dir(xdg_shell_dirs(os.environ if env is None else env))


def resolve_system_shell_dir(env=None, fallback_script_dir=None):
    env = os.environ if env is None else env
    override = env.get("ATMOSPHERA_SYSTEM_SHELL_DIR")
    candidates = [absolute_path(override)] if override else []
    candidates.extend(xdg_shell_dirs(env))
    if fallback_script_dir is not None:
        candidates.append(absolute_path(fallback_script_dir))
    directory = first_shell_dir(candidates)
    if directory is None:
        raise RuntimeError("Could not locate the Atmosphera system shell (shell.qml).")
    return directory


def check_lower_writable_for_overlay(lower_dir):
    paths = [lower_dir, lower_dir / "shell.qml"]
    if (lower_dir / "Modules").is_dir():
        paths.append(lower_dir / "Modules")
    for path in paths:
        if not path.stat().st_mode & stat.S_IWUSR:
            return False, ("Read-only lower layer modes (0444/0555, e.g. Nix store) "
                           "are not writable through fuse-overlayfs yet.")
    return True, ""


def read_version_file(shell_dir):
    try:
        return (shell_dir / "VERSION").read_text(encoding="utf-8").strip()
    except (FileNotFoundError, UnicodeError):
        return ""
