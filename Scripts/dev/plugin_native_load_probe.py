"""Private full-shell native load observer for the source preflight regressions."""

from contextlib import contextmanager
import json
import shutil
import subprocess as sp
import time
from xml.sax.saxutils import escape

from fixture_profile import without_shell_overrides
from plugin_core_probe import FIXTURES, copy_shell_tree, put_json, require
from qml_probe import inject_probe, probe_owner_path


class NativeLoadProbe:
    def __init__(self, command, env, process):
        self.command, self.env, self.process = command, env, process

    def ipc(self, method, *args):
        return sp.check_output([*self.command, "ipc", "call", "nativeLoadProbe", method, *args],
                               env=self.env, text=True, stderr=sp.PIPE, timeout=5).strip()

    def wait(self, method, predicate, *args):
        deadline = time.monotonic() + 25
        last = None
        while self.process.poll() is None and time.monotonic() < deadline:
            try:
                last = json.loads(self.ipc(method, *args))
            except (sp.CalledProcessError, sp.TimeoutExpired, ValueError):
                pass
            else:
                if predicate(last):
                    return last
            time.sleep(.1)
        raise AssertionError(f"{method}{args} did not settle: {last}; exit={self.process.poll()}")


def prepare_profile(work, states, sources=(), placements=()):
    config = work / "config"
    settings = config / "settings"
    settings.mkdir(parents=True, exist_ok=True)
    put_json(config / "settings.json", {"settingsVersion": 62})
    put_json(config / "plugins.json", {"version": 6, "states": states, "sources": list(sources)})
    put_json(settings / "general.json", {"animationDisabled": True})
    put_json(settings / "dock.json", {"enabled": False})
    put_json(settings / "wallpaper.json", {"enabled": False})
    put_json(settings / "bar.json", {"position": "top", "widgets": {
        "left": [{"id": "Clock"}, *placements], "center": [], "right": []}})
    return config


def set_retired_route_mode(shell, mode):
    service = shell / "Services/Plugins/Service.qml"
    text = service.read_text()
    prefix = 'readonly property string _retiredRouteMode: '
    declarations = [prefix + f'"{choice}"' for choice in ("warn", "enforce")]
    matches = [decl for decl in declarations if decl in text]
    require(len(matches) == 1 and text.count(matches[0]) == 1, "expected one load policy switch")
    require(mode in ("warn", "enforce"), mode)
    service.write_text(text.replace(matches[0], prefix + f'"{mode}"', 1))


@contextmanager
def observe(source, work, output, session, *, installed_ui=False, retired_route_mode=None):
    shell = copy_shell_tree(source, work)
    if retired_route_mode is not None:
        set_retired_route_mode(shell, retired_route_mode)
    if (shell / "Scripts/dev").exists():
        shutil.rmtree(shell / "Scripts/dev")
    owner = probe_owner_path(shell)
    owner.write_text(inject_probe(owner.read_text(), "NativeLoadObserver {}"))
    shutil.copyfile(FIXTURES / "plugin-native-load-observer.qml", shell / "NativeLoadObserver.qml")
    runtime, config, cache = (work / name for name in ("r", "config", "cache"))
    runtime.mkdir(mode=0o700)
    cache.mkdir()
    for name in ("home", "data", "state", "xdg"):
        (work / name).mkdir()
    put_json(cache / "shell-state.json", {"changelogState": {"lastSeenVersion": "v" + (shell / "VERSION").read_text().strip()}})
    bus = work / "session.conf"
    bus.write_text(f"""<busconfig>
  <type>session</type><auth>EXTERNAL</auth>
  <listen>unix:path={escape(str(runtime / 'bus'))}</listen>
  <policy context="default">
    <allow send_destination="*"/><allow receive_sender="*"/><allow own="*"/>
  </policy>
</busconfig>
""")
    env = dict(without_shell_overrides(), **session)
    env.update(HOME=str(work / "home"), XDG_RUNTIME_DIR=str(runtime),
               XDG_CONFIG_HOME=str(work / "xdg"), XDG_DATA_HOME=str(work / "data"),
               WAYLAND_DISPLAY="/run/user/1000/wayland-1", PIPEWIRE_RUNTIME_DIR="/run/user/1000",
               ATMOSPHERA_CONFIG_DIR=str(config) + "/", ATMOSPHERA_CACHE_DIR=str(cache) + "/",
               ATMOSPHERA_STATE_DIR=str(work / "state") + "/", ATMOSPHERA_SETTINGS_FILE=str(config / "settings.json"),
               ATMOSPHERA_UPGRADELOG_URL="http://127.0.0.1:9", QML_DISABLE_DISK_CACHE="1",
               QT_FORCE_STDERR_LOGGING="1", NATIVE_LOAD_INSTALLED_UI=str(int(installed_ui)))
    command = ["qs", "--no-color", "-p", str(shell)]
    log_path = output / "shell.log"
    with log_path.open("w") as log, sp.Popen(
            ["timeout", "--kill-after=4s", "100s", "dbus-run-session", "--config-file=" + str(bus),
             "--", *command, "-n"], env=env, stdout=log, stderr=sp.STDOUT) as process:
        probe = NativeLoadProbe(command, env, process)
        try:
            probe.wait("ready", lambda row: row["startup"] and row["core"])
            sp.run([*command, "ipc", "show"], env=env, check=True, capture_output=True, timeout=5)
            yield probe
        finally:
            if process.poll() is None:
                try:
                    probe.ipc("quit")
                except (sp.CalledProcessError, sp.TimeoutExpired):
                    # The bound and joined exit below distinguish a failed startup.
                    pass
            rc = process.wait(timeout=105)
            put_json(output / "joined.json", {"exit": rc})
            require(rc == 0 and "Configuration Loaded" in log_path.read_text(),
                    f"native shell did not join cleanly: {rc}; see {log_path}")
