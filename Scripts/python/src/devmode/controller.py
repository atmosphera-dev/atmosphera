"""The command-line interface for managing persistent DevMode intent."""

import argparse
import importlib.util
import json
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import time

from .overlay import (check_reset_path, classify_upper_entries, ensure_mount_active, find_mount_at,
                       fuse_available, is_disconnected_mount, is_owned_mount, mount_fits_installed,
                       mount_process_alive, require_overlay_supported, reset_all_upper, reset_upper_path,
                       stop_mount_best_effort, sync_file_baselines, systemctl, systemd_available,
                       systemd_matches_paths, unified_diff_for_overrides, validate_mount_paths)
from .paths import (SOURCE_DIR, check_lower_writable_for_overlay, devmode_paths, read_version_file,
                    resolve_system_shell_dir)
from .state import (load_intent, load_mount_info, load_safemode, load_supervisor, save_intent,
                    save_safemode, transaction)


SHELL_UNIT = "atmosphera.service"
CLI = SOURCE_DIR / "Scripts/bash/atmosphera"
LAUNCHER = CLI.with_name("atmosphera-launch")
SHELL_OWNER = CLI.with_name("shell-owner.py")
ACTION_ERRORS = (OSError, RuntimeError, ValueError, subprocess.SubprocessError)


def load_shell_owner():
    spec = importlib.util.spec_from_file_location("shell_owner", SHELL_OWNER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


shell_owner = load_shell_owner()


def owner_property(unique_name, property_name):
    reply = shell_owner.bus("get-property", unique_name, shell_owner.PATH,
                            shell_owner.IFACE, property_name)
    fields = shlex.split(reply)
    return fields[1] if len(fields) == 2 else ""


def running_shell():
    try:
        identity = shell_owner.owner()
        if identity:
            unique_name, pid = identity
            config_path = owner_property(unique_name, "ConfigPath")
            inherited_env = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
            if shell_owner.owner() == identity:
                managed = (b"ATMOSPHERA_DEVMODE=0" in inherited_env
                           or b"ATMOSPHERA_DEVMODE=1" in inherited_env)
                return dict(pid=pid, configPath=config_path, managedLaunch=managed)
    except (OSError, shell_owner.OwnerLookupError):
        pass
    return dict(pid=None, configPath="", managedLaunch=False)


def collect_status(paths, lower):
    intent, safemode, info = load_intent(paths), load_safemode(paths), load_mount_info(paths)
    mount = find_mount_at(paths.merged)
    disconnected = bool(mount and is_disconnected_mount(paths.merged))
    mounted = is_owned_mount(mount, info) and not disconnected
    lower_writable, nix_reason = check_lower_writable_for_overlay(lower)
    version = read_version_file(lower)
    mount_version = info.get("systemVersion", intent["systemVersion"]) if mounted else ""
    return dict(enabled=intent["enabled"], mounted=mounted, disconnected=disconnected,
                busy=mounted and safemode["mountBusy"], runningShell=running_shell(),
                fuseAvailable=fuse_available(), nixUnsupported=not lower_writable,
                nixUnsupportedReason=nix_reason, lowerDir=str(lower), mergedDir=str(paths.merged),
                upperDir=str(paths.upper), systemVersion=version, mountVersion=mount_version,
                upstreamVersionChanged=mounted and not mount_fits_installed(info, lower),
                safemode=safemode, safemodePath=str(paths.safemode_file) if paths.state_dir.is_dir() else "",
                overrides=classify_upper_entries(paths.upper, lower, intent["fileBaselines"]))


def format_status(status):
    shell = status["runningShell"]
    lines = [
        f"DevMode intent: {'on' if status['enabled'] else 'off'}",
        f"Overlay mounted: {'yes' if status['mounted'] else 'no'}",
        f"System shell: {status['lowerDir']}",
        f"Merged shell: {status['mergedDir']}",
        f"Overrides: {status['upperDir']}",
        f"System version: {status['systemVersion'] or 'unknown'}",
    ]
    if not status["fuseAvailable"]:
        lines.append("DevMode requires fuse-overlayfs and fusermount3.")
    if status["nixUnsupported"]:
        lines.append(status["nixUnsupportedReason"])
    if status["disconnected"]:
        lines.append("The FUSE mount is disconnected.")
    if status["busy"]:
        lines.append("The overlay could not be unmounted because it is busy.")
    if status["upstreamVersionChanged"]:
        lines.append(f"The system shell was updated after mounting ({status['mountVersion'] or 'unknown'}).")
    if shell["pid"] is not None:
        route = "managed" if shell["managedLaunch"] else "unmanaged"
        lines.append(f"Running shell: PID {shell['pid']} ({route}), {shell['configPath']}")
    if status["safemode"]["active"]:
        lines.append(f"Safe Mode: {status['safemode']['reason']}\n{status['safemode']['errorText']}")
    for item in status["overrides"]:
        drift = " (upstream changed)" if item["upstreamChanged"] else ""
        lines.append(f"{item['kind']}: {item['path']}{drift}")
    return "\n".join(lines)


def checked_systemctl(*args):
    result = systemctl(*args)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"systemctl --user {' '.join(args)} failed.")


def service_owns_launch(manager, paths, lower):
    return (manager and systemctl("is-active", "--quiet", SHELL_UNIT).returncode == 0
            and systemd_matches_paths(paths, lower))


def pin_supervisor(paths):
    identity = load_supervisor(paths)
    if identity["pid"] > 0 and identity["processStart"]:
        try:
            return shell_owner.Process(identity["pid"], identity["processStart"])
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            pass
    return None


def stop_supervisor(paths):
    process = pin_supervisor(paths)
    if process is None:
        return
    try:
        try:
            signal.pidfd_send_signal(process.fd, signal.SIGTERM)
        except ProcessLookupError:
            return
        if not process.exited(60):
            raise RuntimeError("The DevMode startup supervisor did not stop.")
    finally:
        process.close()


def stop_shell(paths, use_service):
    if use_service:
        checked_systemctl("stop", SHELL_UNIT)
    else:
        stop_supervisor(paths)
        subprocess.run([sys.executable, "-B", SHELL_OWNER, "stop"], check=True, timeout=60)


def launch_shell(paths, use_service):
    if use_service:
        checked_systemctl("start", SHELL_UNIT)
    else:
        paths.runtime_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (paths.runtime_dir / "shell.log").open("ab") as stream:
            subprocess.Popen([LAUNCHER], start_new_session=True, stdin=subprocess.DEVNULL,
                             stdout=stream, stderr=stream)


def record_mount_busy(paths, busy):
    with transaction(paths.lock_file):
        record = load_safemode(paths)
        if record["mountBusy"] != busy:
            save_safemode(paths, {**record, "mountBusy": busy})


def turn_on(paths, lower, manager):
    require_overlay_supported(lower)
    info = load_mount_info(paths)
    validate_mount_paths(lower, paths.upper, paths.work, paths.merged, info)
    use_service = service_owns_launch(manager, paths, lower)
    remount = (is_owned_mount(find_mount_at(paths.merged), info) and mount_process_alive(info)
               and not is_disconnected_mount(paths.merged))
    shell_stopped = False
    try:
        if remount:
            stop_shell(paths, use_service)
            shell_stopped = True
            ok, busy, error = stop_mount_best_effort(paths, manager)
            record_mount_busy(paths, busy)
            if busy:
                raise RuntimeError(f"Close programs using {paths.merged} before restarting DevMode: {error}")
            if not ok:
                raise RuntimeError(f"Could not unmount the overlay before restarting DevMode: {error}")

        # When enabling from off, leave the current shell up until the mount is ready.
        with transaction(paths.lock_file):
            previous = load_intent(paths)
            save_intent(paths, {**previous, "enabled": True})
        try:
            ensure_mount_active(paths, lower, manager)
        except (OSError, RuntimeError, subprocess.TimeoutExpired):
            with transaction(paths.lock_file):
                save_intent(paths, {**load_intent(paths), "enabled": previous["enabled"]})
            raise

        if not shell_stopped:
            stop_shell(paths, use_service)
            shell_stopped = True
        # After the old process has stopped it cannot restore its unconfirmed count.
        with transaction(paths.lock_file):
            record = load_safemode(paths)
            save_safemode(paths, {**record, "active": False, "unconfirmedStarts": 0, "mountBusy": False})
    finally:
        if shell_stopped:
            launch_shell(paths, use_service)


def turn_off(paths, lower, manager):
    with transaction(paths.lock_file):
        save_intent(paths, {**load_intent(paths), "enabled": False})
    use_service = service_owns_launch(manager, paths, lower)
    stop_shell(paths, use_service)
    try:
        ok, busy, error = stop_mount_best_effort(paths, manager)
        record_mount_busy(paths, busy)
        if not ok:
            raise RuntimeError(f"DevMode is off; the overlay could not be unmounted: {error}")
    finally:
        launch_shell(paths, use_service)


def reset_overrides(paths, lower, manager, target):
    validate_mount_paths(lower, paths.upper, paths.work, paths.merged, load_mount_info(paths))
    if target is not None:
        check_reset_path(paths.upper, lower, target)
    use_service = service_owns_launch(manager, paths, lower)
    enabled = load_intent(paths)["enabled"]
    supervisor = pin_supervisor(paths)
    if supervisor is not None:
        supervisor.close()
    was_running = use_service or supervisor is not None or running_shell()["pid"] is not None
    if was_running:
        stop_shell(paths, use_service)
    try:
        ok, busy, error = stop_mount_best_effort(paths, manager)
        record_mount_busy(paths, busy)
        if not ok:
            raise RuntimeError(f"Cannot reset overrides before unmounting: {error}")
        with transaction(paths.lock_file):
            if find_mount_at(paths.merged) or load_mount_info(paths):
                raise RuntimeError("DevMode mount changed during reset; no overrides were reset.")
            if target is None:
                paths.root.mkdir(mode=0o700, parents=True, exist_ok=True)
                reset_all_upper(paths.upper, paths.work)
            else:
                reset_upper_path(paths.upper, lower, target)
            intent = load_intent(paths)
            intent["fileBaselines"] = sync_file_baselines(paths.upper, lower, intent["fileBaselines"])
            save_intent(paths, intent)
    finally:
        if enabled or was_running:
            launch_shell(paths, use_service)


def reload_shell(paths, lower):
    if (running_shell()["configPath"] == str(paths.merged / "shell.qml")
            and not mount_fits_installed(load_mount_info(paths), lower)):
        raise RuntimeError("Atmosphera was updated, and a reload would still read the files from before the update. "
                           "Use 'atmosphera dev on' to restart with the new ones.")
    return subprocess.run([CLI, "ipc", "dev", "reload"], timeout=10).returncode


def detach_operation(paths, argv, manager):
    # Give Settings a file to watch before the first worker can publish its result.
    with transaction(paths.lock_file):
        if not paths.safemode_file.exists():
            save_safemode(paths, load_safemode(paths))
    name = f"atmosphera-devmode-op-{time.time_ns()}"
    command = [sys.executable, "-B", SOURCE_DIR / "Scripts/python/devmode.py"]
    if manager:
        # Transient units inherit the user manager's environment, not the shell's
        # profile or the package wrapper's PATH.
        variables = ("HOME", "PATH", "QML_IMPORT_PATH", "LD_LIBRARY_PATH", "XDG_CONFIG_HOME",
                     "XDG_DATA_DIRS", "XDG_CACHE_HOME", "DBUS_SESSION_BUS_ADDRESS", "WAYLAND_DISPLAY",
                     "NIRI_SOCKET", "HYPRLAND_INSTANCE_SIGNATURE")
        path_overrides = ("XDG_CONFIG_DIRS", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_RUNTIME_DIR",
                          "ATMOSPHERA_SYSTEM_SHELL_DIR", "ATMOSPHERA_STATE_DIR")
        environment = [f"--setenv={key}={os.environ[key]}" for key in variables if key in os.environ]
        environment.extend(f"--setenv={key}={os.environ.get(key, '')}" for key in path_overrides)
        # Keep literal filenames out of systemd's ExecStart argument expansion.
        environment.append(f"--setenv=ATMOSPHERA_DEVMODE_ARGS={json.dumps(argv)}")
        subprocess.run(["systemd-run", "--user", "--quiet", "--collect", f"--unit={name}",
                         *environment, *command, "--from-env"], check=True, timeout=30)
    else:
        paths.runtime_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (paths.runtime_dir / "controller.log").open("ab") as stream:
            subprocess.Popen(["nohup", *command, *argv], start_new_session=True, stdin=subprocess.DEVNULL,
                             stdout=stream, stderr=stream)


def parse_args(argv):
    parser = argparse.ArgumentParser(prog="atmosphera dev", description=__doc__)
    parser.add_argument("--detached", action="store_true")
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("on", "off", "reload", "retry", "dismiss-safemode", "dismiss-action-error"):
        commands.add_parser(command)
    status = commands.add_parser("status")
    status.add_argument("--json", action="store_true")
    diff = commands.add_parser("diff")
    diff.add_argument("file", nargs="?")
    reset = commands.add_parser("reset")
    target = reset.add_mutually_exclusive_group(required=True)
    target.add_argument("file", nargs="?")
    target.add_argument("--all", action="store_true")
    return parser.parse_args(argv)


def strip_detached_flag(argv):
    first_argument = next((index for index, arg in enumerate(argv)
                           if arg == "--" or not arg.startswith("-")), len(argv))
    # argparse also accepts unambiguous abbreviations of the global option.
    return [arg for arg in argv[:first_argument]
            if not (arg.startswith("--") and "--detached".startswith(arg))] + argv[first_argument:]


def record_action_error(paths, error):
    with transaction(paths.lock_file):
        record = load_safemode(paths)
        save_safemode(paths, {**record, "lastActionError": error})


def mutate(paths, lower, args):
    if lower is None and args.command in ("on", "off", "retry", "reset"):
        lower = resolve_system_shell_dir(fallback_script_dir=SOURCE_DIR)
    manager = systemd_available()
    if args.command in ("on", "retry"):
        turn_on(paths, lower, manager)
    elif args.command == "off":
        turn_off(paths, lower, manager)
    elif args.command == "reset":
        reset_overrides(paths, lower, manager, args.file)
    elif args.command == "dismiss-safemode":
        with transaction(paths.lock_file):
            save_safemode(paths, {**load_safemode(paths), "active": False})


def apply_command(paths, lower, args, argv):
    if lower is None and args.command in ("status", "diff", "reload"):
        lower = resolve_system_shell_dir(fallback_script_dir=SOURCE_DIR)
    if args.command == "status":
        status = collect_status(paths, lower)
        print(json.dumps(status, indent=2) if args.json else format_status(status))
        return 0
    if args.command == "diff":
        print(unified_diff_for_overrides(paths.upper, lower, args.file), end="")
        return 0
    if args.command == "reload":
        return reload_shell(paths, lower)

    if args.detached:
        detach_operation(paths, strip_detached_flag(argv), systemd_available())
        return 0
    with transaction(paths.op_lock_file):
        record_action_error(paths, "")
        if args.command != "dismiss-action-error":
            try:
                mutate(paths, lower, args)
            except ACTION_ERRORS as error:
                record_action_error(paths, str(error))
                raise
            record_action_error(paths, "")
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        if argv == ["--from-env"]:
            argv = json.loads(os.environ.pop("ATMOSPHERA_DEVMODE_ARGS", "null"))
            if not isinstance(argv, list) or not all(isinstance(arg, str) for arg in argv):
                raise ValueError("Detached DevMode arguments must be a JSON list of strings.")
        args = parse_args(argv)
        return apply_command(devmode_paths(), None, args, argv)
    except ACTION_ERRORS as error:
        print(f"atmosphera dev: {error}", file=sys.stderr)
        return 1
