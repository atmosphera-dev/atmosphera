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
COMPOSITORS = {'niri', 'mango', 'Hyprland'}
SESSION_ENV = frozenset({
    'XDG_CONFIG_HOME', 'XDG_CONFIG_DIRS', 'XDG_DATA_HOME', 'XDG_DATA_DIRS',
    'XDG_STATE_HOME', 'XDG_CACHE_HOME', 'XDG_CURRENT_DESKTOP', 'XDG_SESSION_DESKTOP',
    'XDG_SESSION_ID', 'XDG_SESSION_TYPE', 'XDG_SEAT', 'XDG_VTNR',
    'LANG', 'LANGUAGE',
})
DISPLAY_ENV = frozenset({'DISPLAY', 'WAYLAND_DISPLAY', 'WAYLAND_SOCKET', 'XAUTHORITY',
                         'NIRI_SOCKET', 'HYPRLAND_INSTANCE_SIGNATURE', 'SWAYSOCK'})


class AdmissionError(Exception):
    pass


class DisplayUnavailable(AdmissionError):
    """The caller has no named live Wayland socket, rather than a denied peer."""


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


def call(*argv):
    return subprocess.run(argv, text=True, capture_output=True, check=True, timeout=20).stdout


def systemd_properties(unit, *properties):
    output = call('systemctl', '--user', 'show', unit, *(f'--property={key}' for key in properties))
    return dict(line.split('=', 1) for line in output.splitlines() if '=' in line)


def proc_identity(pid):
    proc = Path('/proc') / str(pid)
    start = int((proc / 'stat').read_text().rsplit(')', 1)[1].split()[19])
    cgroup, = (line[3:] for line in (proc / 'cgroup').read_text().splitlines() if line.startswith('0::'))
    return start, cgroup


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
        name = Path(os.readlink(f'/proc/{pid}/exe')).name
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


def read_request():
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


def request_admission():
    compositor = compositor_peer(display_socket(), defer_missing=True)
    route = route_for(compositor)
    if not route:
        raise AdmissionError('Graphical target does not belong to this compositor')
    requested = Request(compositor, route)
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
    if state in {'inactive', 'failed'}:
        validate_request(requested)
        atomic_text(request_path(), json.dumps(asdict(requested)))
    call('systemctl', '--user', 'start', LIFETIME)
    validate_request(requested)
    return requested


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


def helper_environment(requested, manager_env):
    validate_request(requested)
    compositor = requested.compositor
    env = dict(manager_env)
    if requested.route == 'direct':
        env = {key: value for key, value in env.items() if key not in DISPLAY_ENV and not is_session_env(key)}
        # /proc exposes only the initial environment. PAM and XDG paths are
        # there; the compositor creates its Wayland and IPC sockets later.
        env.update((key, value) for key, value in process_environment(compositor.pid).items() if is_session_env(key))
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


def notify_ready(route, compositor):
    address = os.environ['NOTIFY_SOCKET']
    if address.startswith('@'):
        address = '\0' + address[1:]
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sender:
        sender.sendto(f'READY=1\nSTATUS={route}: {compositor.name} PID {compositor.pid}'.encode(), address)


def hold_session():
    requested = read_request()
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
