"""Identity and admission shared by the two graphical helper units."""
from dataclasses import asdict, dataclass
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import select
import socket
import struct
import subprocess
import tempfile


LIFETIME = 'atmosphera-session-helpers.service'
TARGET = 'graphical-session.target'
SHELL = 'atmosphera.service'
COMPOSITORS = {'niri', 'mango', 'Hyprland'}
SESSION_ENV = frozenset({
    'XDG_CONFIG_HOME', 'XDG_CONFIG_DIRS', 'XDG_DATA_HOME', 'XDG_DATA_DIRS',
    'XDG_STATE_HOME', 'XDG_CACHE_HOME', 'XDG_CURRENT_DESKTOP', 'XDG_SESSION_DESKTOP',
    'XDG_SESSION_ID', 'XDG_SESSION_TYPE', 'XDG_SEAT', 'XDG_VTNR',
    'LANG', 'LANGUAGE',
})
CONFIG_ENV = frozenset(key for key in SESSION_ENV if key.startswith((
    'XDG_CONFIG_', 'XDG_CACHE_', 'XDG_DATA_', 'XDG_STATE_')))
DISPLAY_ENV = frozenset({'DISPLAY', 'WAYLAND_DISPLAY', 'WAYLAND_SOCKET', 'XAUTHORITY',
                         'NIRI_SOCKET', 'HYPRLAND_INSTANCE_SIGNATURE', 'SWAYSOCK'})


class AdmissionError(Exception):
    pass


class DisplayUnavailable(AdmissionError):
    """The caller has no named live Wayland socket, rather than a denied peer."""


class ProfileUnavailable(AdmissionError):
    """No usable profile belongs to the requested live graphical generation."""


class ProfileMissing(ProfileUnavailable):
    """No live owner has published a profile; file-only provisioning is safe."""


@dataclass(frozen=True)
class Compositor:
    socket: str
    name: str
    pid: int
    start: int
    cgroup: str


@dataclass(frozen=True)
class Request:
    compositor: Compositor
    route: str


@dataclass(frozen=True)
class ProfilePaths:
    settings_file: str
    overrides_dir: str
    config_home: str


@dataclass(frozen=True)
class SessionProfile:
    request: Request
    paths: ProfilePaths
    environment: dict[str, str]


def call(*argv):
    return subprocess.run(argv, text=True, capture_output=True, check=True, timeout=20).stdout


def systemd_properties(unit, *properties):
    output = call('systemctl', '--user', 'show', unit, *(f'--property={key}' for key in properties))
    return dict(line.split('=', 1) for line in output.splitlines() if '=' in line)


def systemd_enrolls_shell():
    if systemd_properties(SHELL, 'LoadState').get('LoadState') != 'loaded':
        return False
    for unit in ('niri.service', TARGET):
        requirements = systemd_properties(unit, 'Wants', 'Requires')
        if any(SHELL in value.split() for value in requirements.values()):
            return True
    return False


def proc_identity(pid):
    proc = Path('/proc') / str(pid)
    start = int((proc / 'stat').read_text(errors='surrogateescape').rsplit(')', 1)[1].split()[19])
    cgroup, = (line[3:] for line in (proc / 'cgroup').read_text().splitlines() if line.startswith('0::'))
    return start, cgroup


def program_path(pid):
    """Path of the program that a process runs, also when an update replaced or removed that file meanwhile."""
    link = f'/proc/{pid}/exe'
    path = os.readlink(link)
    unmarked = path.removesuffix(' (deleted)')
    if unmarked == path:
        return path
    # The kernel appends that text to the path of a file that is gone. A file
    # may really be called so: then the process still runs the file of that name.
    running = os.stat(link)
    try:
        return path if os.path.samestat(os.stat(path), running) else unmarked
    except FileNotFoundError:
        return unmarked


def process_environment(pid):
    entries = Path(f'/proc/{pid}/environ').read_bytes().split(b'\0')
    return dict(os.fsdecode(entry).split('=', 1) for entry in entries if b'=' in entry)


def runtime_dir():
    return Path(os.environ['XDG_RUNTIME_DIR']).resolve(strict=True)


def display_socket():
    display = os.environ.get('WAYLAND_DISPLAY')
    if os.environ.get('WAYLAND_SOCKET'):
        raise AdmissionError('No named Wayland display in the requesting session')
    if not display:
        raise DisplayUnavailable('No named Wayland display in the requesting session')
    path = runtime_dir() / display
    if path.resolve().parent != runtime_dir() or path.is_symlink():
        raise AdmissionError('Wayland display must be a socket in the user runtime directory')
    return path


def compositor_peer(path, *, defer_missing=False):
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(2)
        try:
            client.connect(os.fspath(path))
        except (FileNotFoundError, ConnectionRefusedError) as error:
            if defer_missing:
                raise DisplayUnavailable('The requesting Wayland socket is no longer available') from error
            raise
        pid, uid, _ = struct.unpack('3i', client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if pid < 2 or uid != os.getuid():
            raise AdmissionError('Wayland socket has no same-user compositor peer')
        name = Path(program_path(pid)).name
        if name not in COMPOSITORS:
            raise AdmissionError(f'Unsupported Wayland peer: {name}')
        start, cgroup = proc_identity(pid)
    return Compositor(os.fspath(path), name, pid, start, cgroup)


def select_route(compositor, target_state, managed_pid):
    if compositor is None:
        return None
    if target_state == 'active' and managed_pid == compositor.pid:
        return 'managed'
    if target_state == 'inactive' and not managed_pid:
        return 'direct'
    return None


def route_for(compositor):
    target = systemd_properties(TARGET, 'ActiveState')['ActiveState']
    managed_pid = 0
    if compositor.name == 'niri':
        niri = systemd_properties('niri.service', 'MainPID', 'ControlGroup')
        if niri.get('ControlGroup') == compositor.cgroup:
            managed_pid = int(niri.get('MainPID', 0))
    elif compositor.name == 'Hyprland':
        # atmosphera-hypr-setup imports activation environment before starting
        # its target. Match that display's live peer, not just a desktop label.
        hypr = systemd_properties('hyprland-session.target', 'ActiveState')['ActiveState']
        if hypr == 'active' and target == 'active':
            manager = dict(line.split('=', 1) for line in call('systemctl', '--user', 'show-environment').splitlines()
                           if '=' in line)
            display = manager.get('WAYLAND_DISPLAY')
            if display and compositor_peer(runtime_dir() / display) == compositor:
                managed_pid = compositor.pid
        elif hypr not in {'inactive', 'failed'}:
            return None  # Never fall through to direct during managed startup or teardown.
    return select_route(compositor, target, managed_pid)


def atomic_text(path, text, *, create=False):
    # Link into an empty slot for first installation: no user file can be
    # clobbered by a concurrent create. Other writes are to our private state.
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as stream:
        candidate = Path(stream.name)
        try:
            stream.write(text)
            stream.close()
            if create:
                os.link(candidate, path)
            else:
                candidate.replace(path)
        finally:
            candidate.unlink(missing_ok=True)


def request_path():
    return runtime_dir() / 'atmosphera-helper-request.json'


def profile_paths(record):
    paths = ProfilePaths(**record)
    if not all(isinstance(value, str) and value.startswith('/') and '\0' not in value
               for value in asdict(paths).values()):
        raise ValueError('Session profile paths must be absolute')
    return paths


def session_profile(expected=None):
    try:
        record = json.loads(request_path().read_text())
        request = Request(Compositor(**record['compositor']), record['route'])
        if expected is not None and request != expected:
            if request.compositor != expected.compositor and not owner_still_has_display(request):
                raise ProfileMissing('The previous profile has no live compositor')
            raise ProfileUnavailable('Session profile belongs to a different graphical generation')
        paths = profile_paths(record['paths'])
        env = record['environment']
        if (not isinstance(env, dict) or env.get('XDG_CONFIG_HOME') != paths.config_home
                or env.get('WAYLAND_DISPLAY') != request.compositor.socket
                or not all(isinstance(value, str) and '\0' not in value and key != 'WAYLAND_SOCKET'
                           and (key in DISPLAY_ENV or is_session_env(key)) for key, value in env.items())):
            raise ValueError('Invalid session profile environment')
        validate_request(request)
    except ProfileUnavailable:
        raise
    except FileNotFoundError as error:
        raise ProfileMissing('No live session profile has been published') from error
    except (AdmissionError, KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as error:
        raise ProfileUnavailable('No usable session profile has been published') from error
    return SessionProfile(request, paths, env)


def read_request():
    # Handoff must also recognize the owner left by the previous installed
    # version, even though its record cannot be consumed as a profile.
    record = json.loads(request_path().read_text())
    return Request(Compositor(**record['compositor']), record['route'])


@contextmanager
def serialize_requests():
    fd = os.open(runtime_dir() / 'atmosphera-helper-request.lock',
                 os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def owner_still_has_display(owner):
    try:
        return compositor_peer(owner.compositor.socket) == owner.compositor
    except (FileNotFoundError, ConnectionRefusedError, ProcessLookupError):
        return False


def caller_request():
    compositor = compositor_peer(display_socket(), defer_missing=True)
    route = route_for(compositor)
    if not route:
        raise AdmissionError('Graphical target does not belong to this compositor')
    return Request(compositor, route)


def request_admission(paths=None, *, start=True):
    requested = caller_request()
    state = systemd_properties(LIFETIME, 'ActiveState')['ActiveState']
    if state not in {'inactive', 'failed'}:
        previous = read_request()
        if state == 'deactivating' or previous != requested:
            if state != 'deactivating' and owner_still_has_display(previous):
                raise AdmissionError('Another Atmosphera graphical generation owns the helpers')
            # Join the in-flight teardown (or stop the first-party lifetime
            # unit whose peer is gone). The blocking job has a deadline and
            # includes BindsTo dependents before we can publish a new request.
            call('systemctl', '--user', 'stop', LIFETIME)
            state = systemd_properties(LIFETIME, 'ActiveState')['ActiveState']
            if state not in {'inactive', 'failed'}:
                raise AdmissionError('Previous Atmosphera helper generation did not stop')
    try:
        profile = session_profile(requested)
    except ProfileUnavailable:
        if paths is None:
            raise
        profile = None
    if paths is not None:
        # The shell (or its ExecStartPre) is the only writer. Prepare the
        # complete profile before replacing the previous atomic snapshot.
        paths = profile_paths(paths)
        environment = capture_environment(requested, os.environ)
        environment['XDG_CONFIG_HOME'] = paths.config_home
        if SessionProfile(requested, paths, environment) != profile:
            validate_request(requested)
            record = dict(asdict(requested), paths=asdict(paths), environment=environment)
            atomic_text(request_path(), json.dumps(record))
            profile = session_profile(requested)
    if start:
        call('systemctl', '--user', 'start', LIFETIME)
    validate_request(requested)
    return profile


def validate_request(requested):
    compositor = requested.compositor
    if compositor_peer(compositor.socket) != compositor or route_for(compositor) != requested.route:
        raise AdmissionError('The requested graphical session is no longer available')


def is_session_env(key):
    return key in SESSION_ENV or key.startswith(('LC_', 'XKB_', 'FCITX_'))


def hyprland_signature(compositor):
    instances = json.loads(call('hyprctl', '-j', 'instances'))
    display = Path(compositor.socket).name
    matches = [item.get('instance') for item in instances
               if item.get('pid') == compositor.pid and item.get('wl_socket') == display]
    if len(matches) != 1 or not isinstance(matches[0], str) or not matches[0] or Path(matches[0]).name != matches[0] or matches[0] == '..':
        raise AdmissionError('No unique Hyprland instance for the admitted display')
    return matches[0]


def capture_environment(requested, shell_env):
    validate_request(requested)
    compositor = requested.compositor
    env = {key: value for key, value in shell_env.items() if key in DISPLAY_ENV or is_session_env(key)}
    if requested.route == 'direct':
        env = {key: value for key, value in env.items() if key in CONFIG_ENV}
        # /proc exposes only the initial environment. PAM and XDG paths are
        # there; the compositor creates its Wayland and IPC sockets later.
        env.update((key, value) for key, value in process_environment(compositor.pid).items()
                   if is_session_env(key) and key not in CONFIG_ENV)
        if compositor.name == 'niri':
            display = Path(compositor.socket)
            ipc = display.with_name(f'niri.{display.name}.{compositor.pid}.sock')
            # niri names this socket from its actual display and PID. Verify
            # the peer rather than trusting a manager variable or filename.
            peer = compositor_peer(ipc)
            if peer != Compositor(str(ipc), compositor.name, compositor.pid, compositor.start, compositor.cgroup):
                raise AdmissionError('Niri IPC does not belong to the same compositor')
            env['NIRI_SOCKET'] = str(ipc)
        elif compositor.name == 'Hyprland':
            env['HYPRLAND_INSTANCE_SIGNATURE'] = hyprland_signature(compositor)
        validate_request(requested)
    env.pop('WAYLAND_SOCKET', None)
    env['WAYLAND_DISPLAY'] = compositor.socket
    return env


def helper_environment(profile, manager_env):
    env = {key: value for key, value in manager_env.items() if key not in DISPLAY_ENV and not is_session_env(key)}
    return dict(env, **profile.environment)


def notify_ready(route, compositor):
    address = os.environ['NOTIFY_SOCKET']
    if address.startswith('@'):
        address = '\0' + address[1:]
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sender:
        sender.sendto(f'READY=1\nSTATUS={route}: {compositor.name} PID {compositor.pid}'.encode(), address)


def hold_session():
    requested = session_profile().request
    compositor = requested.compositor
    pidfd = os.pidfd_open(compositor.pid)
    try:
        watcher = select.poll()
        watcher.register(pidfd, select.POLLIN)
        validate_request(requested)
        if watcher.poll(0):
            raise AdmissionError('The requested graphical session is no longer available')
        # Managed stop propagates through PartOf; the same peer watch also
        # covers a compositor crash before a session runner stops its target.
        notify_ready(requested.route, compositor)
        watcher.poll()
    finally:
        os.close(pidfd)
