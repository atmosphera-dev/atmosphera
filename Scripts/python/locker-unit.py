#!/usr/bin/env python3
"""Exact session locker units and generation fencing, not backend policy.

Management requests are JSON on stdin. The QML owner chooses adapters and
fallbacks; this adapter serializes launch/grant/auth/retirement transactions,
records systemd identities, and enforces only an ungranted startup deadline.
No operation here performs a Wayland unlock or accepts a password.
"""
import argparse
import base64
from contextlib import contextmanager
from copy import deepcopy
import ctypes
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import time


FIELDS = ('ActiveState', 'SubState', 'InvocationID', 'ControlGroup', 'MainPID', 'Result')
CLIENT_FIELDS = ('ready', 'requested', 'locked', 'secure', 'terminal', 'authenticated', 'retiring')
DISPLAY_ENV = ('WAYLAND_DISPLAY', 'DISPLAY', 'NIRI_SOCKET', 'HYPRLAND_INSTANCE_SIGNATURE',
               'SWAYSOCK', 'XDG_CURRENT_DESKTOP', 'XDG_SESSION_TYPE', 'XDG_RUNTIME_DIR',
               'DBUS_SESSION_BUS_ADDRESS', 'XDG_CONFIG_HOME', 'XDG_CONFIG_DIRS',
               'XDG_CACHE_HOME', 'XDG_STATE_HOME', 'XDG_DATA_HOME', 'XDG_DATA_DIRS',
               'ATMOSPHERA_CONFIG_DIR', 'ATMOSPHERA_CACHE_DIR', 'ATMOSPHERA_STATE_DIR',
               'ATMOSPHERA_SETTINGS_FILE', 'ATMOSPHERA_PAM_SERVICE', 'ATMOSPHERA_PAM_INACTIVITY_TIMEOUT_MS',
               'QT_QPA_PLATFORM',
               'QML_IMPORT_PATH', 'TMPDIR', 'PATH', 'HOME', 'USER', 'LANG', 'LC_ALL', 'WAYLAND_DEBUG')


class Refused(RuntimeError):
    pass


def command(args, timeout=10, check=True):
    return subprocess.run(args, text=True, capture_output=True, timeout=timeout, check=check)


def properties(args):
    return dict(row.split('=', 1) for row in command(args).stdout.splitlines() if '=' in row)


def proc_identity(pid):
    try:
        body = Path(f'/proc/{int(pid)}/stat').read_text(errors='surrogateescape')
        fields = body.rsplit(')', 1)[1].split()
        if fields[0] == 'Z':
            return None
        return {'pid': int(pid), 'start': fields[19]}
    except (FileNotFoundError, ProcessLookupError):
        return None


def same_process(identity):
    return identity is not None and proc_identity(identity['pid']) == identity


def boot_id():
    return Path('/proc/sys/kernel/random/boot_id').read_text().strip()


def standalone_report_owner():
    identity = proc_identity(os.getppid())
    if identity is None:
        raise Refused('standalone report requires a live parent')
    identity['boot'] = boot_id()
    return identity, 'standalone-{boot}-{pid}-{start}'.format(**identity)


def prepare_report(prefix='client'):
    root = runtime_root()
    with tempfile.NamedTemporaryFile(mode='w', dir=root, prefix=prefix + '-', suffix='.report.json', delete=False) as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write('{}\n')
        stream.flush()
        os.fsync(stream.fileno())
    return {'path': stream.name, 'token': secrets.token_hex(24)}


def refresh_report(data, role, record):
    info = record.get('reportInfo')
    identity = record.get('clientIdentity')
    if info and identity and not record.get('reportRetired'):
        try:
            path = Path(info['path'])
            if path.parent != runtime_root() or not path.name.endswith('.report.json'):
                raise Refused('invalid client report path')
            # O_NONBLOCK: a FIFO without writer must be rejected, not block
            # every other operation behind this session lock.
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd) as stream:
                metadata = os.fstat(stream.fileno())
                if metadata.st_uid != os.getuid() or stat.S_IMODE(metadata.st_mode) != 0o600 or not stat.S_ISREG(metadata.st_mode):
                    raise Refused('invalid client report ownership/mode')
                text = stream.read(4097)
            if len(text) > 4096:
                raise Refused('invalid client report size')
            report = json.loads(text)
            if not isinstance(report, dict):
                raise Refused('client report must be an object')
            if report:
                expected = {'schema': 1, 'session': data['session'], 'generation': data['generation'],
                    'role': role, 'invocation': record['identity']['InvocationID'],
                    'identity': identity, 'token': info['token']}
                if any(report.get(key) != value for key, value in expected.items()):
                    raise Refused('client report identity mismatch')
                sequence = report.get('sequence')
                event = report.get('event')
                if type(sequence) is not int or sequence < 1 or event not in ('locked', 'finished', 'authenticated-unlock'):
                    raise Refused('invalid client report event/sequence')
                if event in ('locked', 'authenticated-unlock') and report.get('everSecure') is not True:
                    raise Refused('client report lacks secure history')
                if event == 'authenticated-unlock' and data.get('authRole') != role:
                    raise Refused('client report lacks authentication fence')
                previous = record.get('protocolReport')
                if previous is None or sequence > previous['sequence']:
                    record['protocolReport'] = report
                elif sequence == previous['sequence'] and report != previous:
                    raise Refused('client report sequence was rewritten')
            record.pop('reportError', None)
        except (OSError, ValueError, Refused) as error:
            # Invalid/missing evidence cannot create a new secure or auth fact.
            record['reportError'] = str(error)
    report = record.get('protocolReport')
    client_alive = identity is not None and same_process(identity)
    if not client_alive and record.get('client'):
        record['client'].update(ready=False, secure=False, locked=False, authenticated=False)
    record['protocolOutcome'] = 'unknown'
    if not report:
        if record.get('client'):
            record['client']['secure'] = False
            record['client']['authenticated'] = False
            if record['client'].get('settlement') in ('finished', 'authenticated-unlock'):
                record['client']['terminal'] = False
                record['client']['settlement'] = ''
        return
    client = record.setdefault('client', {})
    record['everSecure'] = record.get('everSecure', False) or report.get('everSecure') is True
    client['requested'] = True
    if report['event'] == 'locked':
        # A live wrapper/cgroup is not the protocol holder. Retain secure
        # history for fail-closed recovery, never current confirmation after
        # the registered client's exact process lifetime has ended.
        record['protocolOutcome'] = 'locked' if client_alive else 'unknown'
        client['locked'] = client_alive
        client['secure'] = client_alive
    else:
        authenticated = report['event'] == 'authenticated-unlock'
        record['protocolOutcome'] = 'authenticated-unlock' if authenticated else 'finished'
        # A terminal client can no longer be granted or receive a handover.
        client.update(ready=False, locked=False, secure=False, terminal=True, authenticated=authenticated,
            settlement='authenticated-unlock' if authenticated else 'finished')


def cgroup_members(group):
    if not group or group == '/' or '..' in Path(group).parts:
        raise Refused('invalid saved control group')
    root = Path('/sys/fs/cgroup') / group.lstrip('/')
    if not root.exists():
        return []
    members = []
    for file in [root / 'cgroup.procs', *root.glob('**/cgroup.procs')]:
        try:
            for pid in file.read_text().split():
                identity = proc_identity(pid)
                if identity and identity not in members:
                    members.append(identity)
        except FileNotFoundError:
            pass
    return members


def unit_status(name):
    args = ['systemctl', '--user', 'show', name]
    for field in FIELDS:
        args += ['-p', field]
    result = command(args, check=False)
    if result.returncode and 'not found' not in result.stderr and 'could not be found' not in result.stderr:
        raise Refused('cannot inspect exact unit: ' + result.stderr.strip())
    values = dict(row.split('=', 1) for row in result.stdout.splitlines() if '=' in row)
    return {key: values.get(key, '') for key in FIELDS}


def wayland_peer():
    """Kernel identity of the actual display endpoint, independent of backend IPC."""
    display = os.environ.get('WAYLAND_DISPLAY', '')
    if not display:
        raise Refused('no Wayland display identity')
    path = Path(display)
    if not path.is_absolute():
        runtime = Path(os.environ.get('XDG_RUNTIME_DIR', ''))
        if not runtime.is_absolute():
            raise Refused('Wayland display requires an absolute runtime directory')
        path = runtime / path
    try:
        metadata = os.stat(path)
        if not stat.S_ISSOCK(metadata.st_mode) or metadata.st_uid != os.getuid():
            raise Refused('invalid Wayland display ownership/type')
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
            peer.settimeout(2)
            peer.connect(str(path))
            pid, uid, _gid = struct.unpack('3i', peer.getsockopt(
                socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('3i')))
        if uid != os.getuid() or pid <= 1:
            raise Refused('Wayland peer does not identify this user\'s compositor')
        return pid
    except OSError as error:
        raise Refused('cannot inspect Wayland display peer: ' + str(error)) from error


def graphical_session(wanted=None):
    ids = [row.split()[0] for row in command(['loginctl', 'list-sessions', '--no-legend', '--no-pager']).stdout.splitlines() if row.split()]
    candidates = {}
    for sid in ids:
        info = properties(['loginctl', 'show-session', sid, '-p', 'Id', '-p', 'User',
                           '-p', 'Type', '-p', 'Class', '-p', 'State', '-p', 'Remote', '-p', 'Seat'])
        if (info.get('User') == str(os.getuid()) and info.get('Type') == 'wayland'
                and info.get('Class') == 'user' and info.get('Remote') == 'no'
                and info.get('State') in ('active', 'online')):
            candidates[info['Id']] = info
    # A compositor's own PID binds a systemd-launched shell to its graphical
    # session rather than to this management command's SSH/login session.
    compositor_pid = None
    compositor_comm = None
    socket = os.environ.get('NIRI_SOCKET', '')
    if socket:
        match = re.fullmatch(r'niri\..+\.(\d+)\.sock', Path(socket).name)
        if not match or not stat.S_ISSOCK(os.stat(socket).st_mode) or os.stat(socket).st_uid != os.getuid():
            raise Refused('invalid niri display identity')
        compositor_pid = int(match[1])
        compositor_comm = 'niri'
    elif os.environ.get('HYPRLAND_INSTANCE_SIGNATURE'):
        instances = json.loads(command(['hyprctl', '-j', 'instances']).stdout)
        instances = [item for item in instances if item.get('instance') == os.environ['HYPRLAND_INSTANCE_SIGNATURE']]
        if len(instances) != 1:
            raise Refused('ambiguous Hyprland display identity')
        compositor_pid = int(instances[0]['pid'])
        compositor_comm = 'Hyprland'
    else:
        # Sway, Mango, Labwc and generic Wayland sessions need no backend PID
        # hint: SO_PEERCRED identifies the server behind the connected display.
        # Desktop names and the shell/manager's session variables are not proof.
        compositor_pid = wayland_peer()
    if compositor_comm is not None and wayland_peer() != compositor_pid:
        raise Refused('backend identity does not match the Wayland display peer')
    process = Path(f'/proc/{compositor_pid}')
    identity = proc_identity(compositor_pid)
    try:
        if (identity is None or process.stat().st_uid != os.getuid()
                or (compositor_comm is not None and (process / 'comm').read_text(errors='surrogateescape').strip() != compositor_comm)):
            raise Refused('display PID does not identify this user\'s compositor')
        groups = (process / 'cgroup').read_text()
        scopes = re.findall(r'/session-([^/\n]+)\.scope(?:/|\n|$)', groups)
        if scopes:
            # A scope is authoritative, even if ineligible: never override it
            # with an environment value pointing at a different login session.
            candidates = [sid for sid in candidates if sid in scopes]
        else:
            # niri-session and uwsm launch compositors in the user manager,
            # outside session-*.scope. Only that verified compositor's own
            # environment can associate it with a strict local Wayland login.
            environment = dict(entry.split('=', 1) for entry in
                os.fsdecode((process / 'environ').read_bytes()).split('\0') if '=' in entry)
            sid = environment.get('XDG_SESSION_ID', '')
            seat = environment.get('XDG_SEAT', '')
            candidates = [sid] if (sid in candidates and seat
                and candidates[sid].get('Seat') == seat) else []
        if not same_process(identity):
            raise Refused('display compositor changed during session discovery')
    except OSError as error:
        raise Refused('cannot inspect display compositor: ' + str(error)) from error
    if len(candidates) != 1 or (wanted is not None and candidates[0] != wanted):
        raise Refused('graphical session does not match the display')
    return candidates[0]


def runtime_root():
    runtime = Path(os.environ.get('XDG_RUNTIME_DIR', ''))
    if (not runtime.is_absolute() or runtime.stat().st_uid != os.getuid()
            or runtime.is_symlink()):
        raise Refused('invalid user runtime directory')
    root = runtime / 'atmosphera-lock'
    root.mkdir(mode=0o700, exist_ok=True)
    info = root.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise Refused('locker runtime directory is not private')
    return root


def escaped_session(session):
    if not isinstance(session, str) or not session or '/' in session or '\0' in session:
        raise Refused('invalid session ID')
    return command(['systemd-escape', '--', session]).stdout.strip()


class Session:
    def __init__(self, session):
        self.session = session
        self.escaped = escaped_session(session)
        self.root = runtime_root()
        self.path = self.root / (self.escaped + '.json')

    @contextmanager
    def locked(self, generation=None):
        fd = os.open(self.root / (self.escaped + '.lock'), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'r+') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW)
            except FileNotFoundError:
                data = None
            else:
                with os.fdopen(fd) as stream:
                    data = json.load(stream)
                if (data['session'] != self.session or data['boot'] != boot_id()
                        or data['uid'] != os.getuid()):
                    raise Refused('descriptor identity mismatch')
            if generation is not None and (data is None or data['generation'] != generation):
                raise Refused('stale locker generation')
            yield data

    def write(self, data):
        name = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', dir=self.root, prefix='.' + self.escaped + '-', delete=False) as stream:
                name = stream.name
                os.fchmod(stream.fileno(), 0o600)
                json.dump(data, stream, separators=(',', ':'))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
            name = None
        finally:
            if name is not None:
                os.unlink(name)

    def name(self, role):
        if role not in ('real', 'emergency', 'prehook', 'lockhook', 'unlockhook'):
            raise Refused('unknown locker role')
        prefix = {'real': 'atmosphera-lockscreen-', 'emergency': 'atmosphera-emergency-lock-'}.get(role, 'atmosphera-lock-' + role + '-')
        return prefix + self.escaped + '.service'

    def write_settings(self, data, settings_json):
        if not isinstance(settings_json, str) or not isinstance(json.loads(settings_json), dict):
            raise Refused('settings view must be an encoded object')
        path = self.root / (self.escaped + '-' + data['generation'] + '.settings.json')
        revision = data.get('settingsRevision', 0) + 1
        header = json.dumps({'schema': 1, 'session': self.session, 'generation': data['generation'],
                             'revision': str(revision)}, separators=(',', ':'))
        # Keep ConfigQml's exact numeric tokens verbatim. Parsing then dumping
        # the values here would round floating-point JSON observation tokens.
        text = header[:-1] + ',"values":' + settings_json + '}'
        name = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', dir=self.root, prefix='.' + self.escaped + '-settings-', delete=False) as stream:
                name = stream.name
                os.fchmod(stream.fileno(), 0o600)
                stream.write(text)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, path)
            name = None
        finally:
            if name is not None:
                os.unlink(name)
        data['settingsPath'] = str(path)
        data['settingsRevision'] = revision


def observe(record, status=None, observer_pid=None):
    current = (status or unit_status)(record['name'])
    saved = record.get('identity')
    same = bool(saved and current['InvocationID'] == saved['InvocationID'])
    if saved and current['InvocationID'] and not same:
        raise Refused('exact unit was replaced by another invocation')
    if same and current['ControlGroup'] and current['ControlGroup'] != saved['ControlGroup']:
        raise Refused('recorded invocation changed control group')
    group = saved['ControlGroup'] if saved else ''
    members = [item for item in cgroup_members(group) if item['pid'] != observer_pid] if group else []
    alive = [item for item in record.get('members', []) if same_process(item)]
    gone = not members and not alive and current['ActiveState'] in ('', 'inactive', 'failed')
    if saved and group and members:
        record['members'] = members
    return {'unit': current, 'sameInvocation': same, 'members': members, 'gone': gone}


def stop_record(record):
    observation = observe(record)
    if observation['gone']:
        return observation
    if not observation['sameInvocation']:
        raise Refused('cannot stop unit without matching invocation')
    command(['systemctl', '--user', 'stop', record['name']], timeout=8)
    until = time.monotonic() + 5
    while time.monotonic() < until:
        observation = observe(record)
        if observation['gone']:
            return observation
        time.sleep(.025)
    raise Refused('owned invocation/cgroup did not finish stopping')


def valid_client(data, role, pid):
    record = data['units'].get(role)
    if not record or not record.get('identity'):
        raise Refused('no recorded client invocation')
    identity = proc_identity(pid)
    observation = observe(record, observer_pid=os.getpid())
    if identity is None or identity not in observation['members'] or not observation['sameInvocation']:
        raise Refused('client is not in the recorded invocation')
    previous = record.get('clientIdentity')
    if previous is not None and previous != identity:
        raise Refused('another client already registered for this invocation')
    record['clientIdentity'] = identity
    return record


def client_reply(data, role):
    record = data['units'][role]
    return {'grant': bool(record.get('grant') and data['phase'] not in ('unlocking', 'settled')),
             'retire': bool(record.get('retire') or data['phase'] == 'settled'),
            'externalUnlocked': bool(role == 'emergency' and data['snapshot']['adapter'] != 'bundled'
                                     and data.get('sessionUnlockObserved') and not data.get('probeRaceWon')),
            'phase': data['phase'], 'generation': data['generation'],
             'report': dict(record['reportInfo'], schema=1, session=data['session'], generation=data['generation'],
                 role=role, invocation=record['identity']['InvocationID'], identity=record['clientIdentity'])}


def refresh_reports(data):
    for role, record in data['units'].items():
        if role in ('real', 'emergency'):
            refresh_report(data, role, record)


def inspect(session, data, status=None):
    original = deepcopy(data)
    refresh_reports(data)
    observations = {role: observe(record, status or unit_status) for role, record in data['units'].items()}
    if data != original:
        session.write(data)
    return {'descriptor': data, 'units': observations, 'now': time.monotonic()}


def manage(job):
    operation = job['operation']
    if operation == 'discover':
        sid = graphical_session()
        # niri's dead-client replacement was verified against the installed
        # protocol implementation. Other compositors remain fail-closed until
        # their restore option AND the corresponding takeover proof are known.
        return {'session': sid, 'now': time.monotonic(), 'takeover': bool(os.environ.get('NIRI_SOCKET')),
                'environment': {k: os.environ[k] for k in DISPLAY_ENV if k in os.environ}}
    session = Session(job['session'])
    if operation == 'begin':
        graphical_session(session.session)
        with session.locked() as old:
            if old is not None:
                if old['phase'] != 'settled' or any(not observe(record)['gone'] for record in old['units'].values()):
                    raise Refused('reconcile the existing generation before beginning another')
            for role in ('real', 'emergency', 'prehook', 'lockhook', 'unlockhook'):
                if unit_status(session.name(role))['ActiveState'] not in ('', 'inactive', 'failed'):
                    raise Refused('session unit exists without adoptable descriptor')
            now = time.monotonic()
            data = {'schema': 1, 'session': session.session, 'uid': os.getuid(),
                    'boot': boot_id(),
                    'generation': secrets.token_hex(24), 'requestedAt': now,
                    'emergencyAt': now + 3, 'deadline': now + 30,
                    'phase': 'starting', 'snapshot': job['snapshot'],
                    'environment': {k: os.environ[k] for k in DISPLAY_ENV if k in os.environ},
                    'units': {}, 'handoverCommitted': False, 'authRole': None,
                    'suspendPending': job['snapshot'].get('suspendAfterSecure') is True,
                    'contractRequested': False, 'contractFailed': False, 'realLaunchFailed': False,
                    'probeEvents': {}, 'sleepWindow': 1 if job['snapshot'].get('sleepWindow') else 0,
                    'sleepWindowActive': job['snapshot'].get('sleepWindow') is True,
                    'probeRaceWon': False}
            if isinstance(job.get('attempt'), str):
                data['beginAttempt'] = job['attempt']
            if job.get('settingsJson') is not None:
                session.write_settings(data, job['settingsJson'])
            session.write(data)
            return data
    with session.locked(None if operation == 'inspect' else job['generation']) as data:
        if data is None:
            return {'descriptor': None, 'now': time.monotonic()}
        if operation == 'inspect':
            return inspect(session, data)
        refresh_reports(data)
        role = job.get('role')
        if operation == 'settings':
            if data['phase'] in ('unlocking', 'settled'):
                raise Refused('generation no longer accepts settings input')
            session.write_settings(data, job['settingsJson'])
            session.write(data)
            return {'revision': data['settingsRevision']}
        if operation == 'launch':
            if data['phase'] == 'settled' or (data['phase'] == 'unlocking' and role != 'unlockhook'):
                raise Refused('generation has lost launch authority')
            name = session.name(role)
            previous = data['units'].get(role)
            if previous and not observe(previous)['gone']:
                return previous
            if role == 'emergency' and data['snapshot']['adapter'] != 'bundled':
                if data.get('sessionUnlockObserved') and not data.get('probeRaceWon'):
                    raise Refused('external unlock revoked probe launch authority')
                events = job.get('events', [])
                if events and all(event in data.get('probeEvents', {}) for event in events):
                    raise Refused('probe events were already consumed')
            if role == 'emergency' and data['handoverCommitted']:
                real = data['units'].get('real')
                if real and not observe(real)['gone']:
                    raise Refused('cannot recover emergency while takeover candidate is live')
                data['handoverCommitted'] = False
                data['phase'] = 'fallback'
            args = ['systemd-run', '--user', '--unit=' + name, '--slice=session.slice', '--collect',
                    '--property=KillMode=control-group', '--property=TimeoutStopSec=2s',
                    '--property=SendSIGKILL=yes', '--property=ExitType=cgroup']
            environment = dict(data['environment'], ATMOSPHERA_LOCK_SESSION=data['session'],
                               ATMOSPHERA_LOCK_GENERATION=data['generation'], ATMOSPHERA_LOCK_ROLE=role,
                                 ATMOSPHERA_LOCK_ADAPTER=str(Path(__file__).resolve()))
            report_info = prepare_report(session.escaped + '-' + data['generation'] + '-' + role) if role in ('real', 'emergency') else None
            if role == 'real' and data['snapshot']['adapter'] == 'bundled' and data.get('settingsPath'):
                environment['ATMOSPHERA_LOCK_SETTINGS_FILE'] = data['settingsPath']
            args += ['--setenv=' + key + '=' + value for key, value in environment.items()]
            startup_deadline = 'none'
            if role == 'real' and data['snapshot']['adapter'] == 'bundled':
                startup_deadline = str(data['deadline'])
            elif role in ('prehook', 'unlockhook'):
                startup_deadline = str(time.monotonic() + 5)
            # systemd versions differ in ExecStart environment expansion. An
            # encoded argument is inert on both old and new versions; decode
            # only inside the wrapper, then let sh interpret the original once.
            encoded = base64.b64encode(os.fsencode(job['command'])).decode('ascii')
            args += ['--', sys.executable, str(Path(__file__).resolve()), 'run', '--generation',
                     data['generation'], '--deadline', startup_deadline,
                     '--command-encoded', encoded]
            try:
                command(args)
            except BaseException:
                if report_info:
                    Path(report_info['path']).unlink(missing_ok=True)
                raise
            identity = unit_status(name)
            if not identity['InvocationID'] or not identity['ControlGroup']:
                raise Refused('new unit has no invocation/cgroup identity')
            record = {'name': name, 'identity': identity, 'members': cgroup_members(identity['ControlGroup']),
                       'startedAt': time.monotonic(), 'grant': role == 'emergency', 'retire': False, 'client': None}
            if report_info:
                record['reportInfo'] = report_info
            if previous:
                data.setdefault('retiredInvocations', []).append(previous)
            data['units'][role] = record
            if role == 'emergency':
                record['probeEvents'] = job.get('events', [])
                for event in job.get('events', []):
                    data.setdefault('probeEvents', {})[event] = identity['InvocationID']
            session.write(data)
            return record
        if operation == 'client':
            pid = int(job['pid'])
            if os.getppid() != pid:
                raise Refused('client publication must come from its own process')
            before = deepcopy(data)
            record = valid_client(data, role, pid)
            payload = job['status']
            if payload.get('session') != data['session'] or payload.get('generation') != data['generation'] or payload.get('role') != role:
                raise Refused('client protocol identity mismatch')
            record['client'] = {key: payload.get(key) is True for key in CLIENT_FIELDS}
            # A client that publishes a terminal state is never ready for grant.
            record['client']['ready'] = record['client']['ready'] and not record['client']['terminal']
            settlement = payload.get('settlement', '')
            record['client']['settlement'] = settlement if settlement in ('finished', 'retired', 'authenticated-unlock', 'authentication-revoked', 'stale-generation') else ''
            refresh_report(data, role, record)
            if role == 'real' and time.monotonic() >= data['deadline'] and not record['grant'] and not record.get('everSecure'):
                record['retire'] = True
            if data != before:
                session.write(data)
            return dict(client_reply(data, role), descriptorPath=str(session.path))
        if operation == 'grant':
            record = data['units'][role]
            if data['phase'] in ('unlocking', 'settled') or record['retire']:
                return {'granted': False}
            if role == 'real' and time.monotonic() >= data['deadline']:
                return {'granted': False}
            if not record.get('client') or not record['client']['ready'] or observe(record)['gone']:
                return {'granted': False}
            other = data['units'].get('emergency' if role == 'real' else 'real')
            if role == 'real' and other and data['handoverCommitted'] and not observe(other)['gone']:
                return {'granted': False}
            record['grant'] = True
            record['grantedAt'] = time.monotonic()
            session.write(data)
            return {'granted': True}
        if operation == 'handover':
            emergency = data['units'].get('emergency')
            real = data['units'].get('real')
            if (data['phase'] in ('unlocking', 'settled') or data['authRole'] is not None
                    or not emergency or not emergency.get('client') or not emergency['client']['secure']
                    or observe(emergency)['gone'] or not real or not real.get('client')
                    or not real['client']['ready'] or observe(real)['gone'] or time.monotonic() >= data['deadline']):
                return {'committed': False}
            data['handoverCommitted'] = True
            data['handoverAt'] = time.monotonic()
            data['phase'] = 'handing-over'
            emergency['retire'] = True
            emergency['grant'] = False
            session.write(data)
            return {'committed': True}
        if operation == 'authenticated':
            pid = int(job['pid'])
            if os.getppid() != pid:
                raise Refused('authentication fence must come from its client')
            record = valid_client(data, role, pid)
            if (data['phase'] == 'settled' or record['retire']
                    or (role == 'emergency' and data['handoverCommitted'])
                    or data['authRole'] not in (None, role)):
                return {'unlock': False, 'retire': True}
            # This is a mechanical compare-and-set and stop barrier. Only the
            # caller's private successful-PAM path consumes the returned permit.
            # Merely observing this descriptor can never unlock another client.
            data['authRole'] = role
            data['phase'] = 'unlocking'
            for other in data['units'].values():
                other['grant'] = False
            session.write(data)
            for other_role, other in data['units'].items():
                if other_role != role:
                    other['retire'] = True
                    stop_record(other)
            session.write(data)
            return {'unlock': True, 'retire': False}
        if operation == 'stop':
            record = data['units'][role]
            if job.get('unlessSecure') is True and (record.get('client') or {}).get('secure') and not observe(record)['gone']:
                # A timeout retirement re-checks the refreshed report in this
                # transaction: a candidate that just locked is kept.
                return {'stopped': False, 'secure': True}
            if (role == 'emergency' and data['snapshot']['adapter'] != 'bundled'
                    and data.get('sessionUnlockObserved') and data['phase'] not in ('unlocking', 'settled')
                    and not observe(record)['gone'] and not (record.get('client') or {}).get('terminal')):
                raise Refused('resolve the in-flight emergency probe before retirement')
            record['grant'] = False
            record['retire'] = True
            session.write(data)
            result = stop_record(record)
            session.write(data)
            return result
        if operation == 'phase':
            if data['phase'] == 'unlocking' and job['phase'] != 'settled':
                return data
            data['phase'] = job['phase']
            session.write(data)
            return data
        if operation == 'intent':
            if data['phase'] not in ('unlocking', 'settled'):
                data['suspendPending'] = data.get('suspendPending', False) or job.get('suspendAfterSecure') is True
                if job.get('unconfirmed') is True and not data.get('sessionUnlockObserved'):
                    # Addendum 07: each request while unconfirmed is one probe event.
                    data['unconfirmedRequests'] = data.get('unconfirmedRequests', 0) + 1
            session.write(data)
            return data
        if operation == 'consume-suspend':
            pending = data.get('suspendPending', False) and data['phase'] not in ('unlocking', 'settled')
            data['suspendPending'] = False
            session.write(data)
            return {'pending': pending}
        if operation == 'sleep-window':
            active = job.get('active') is True
            if (active and not data.get('sleepWindowActive') and data['phase'] not in ('unlocking', 'settled')
                    and not data.get('sessionUnlockObserved')):
                data['sleepWindow'] = data.get('sleepWindow', 0) + 1
            data['sleepWindowActive'] = active
            session.write(data)
            return data
        if operation == 'cover-probe-events':
            record = data['units']['emergency']
            if observe(record)['gone'] or (record.get('client') or {}).get('terminal'):
                return {'covered': False}
            for event in job['events']:
                data.setdefault('probeEvents', {})[event] = record['identity']['InvocationID']
            session.write(data)
            return {'covered': True}
        if operation == 'probe-race':
            record = data['units']['emergency']
            client = record.get('client') or {}
            if observe(record)['gone'] or not client.get('secure') or client.get('terminal'):
                return {'retained': False}
            first = not data.get('probeRaceWon')
            data['probeRaceWon'] = True
            data['sessionUnlockObserved'] = False
            session.write(data)
            return {'retained': True, 'first': first}
        if operation == 'note':
            # Durable owner observations/once-only effects, not lock policy.
            for key in ('contractRequested', 'contractFailed', 'realLaunchFailed', 'lockHookStarted',
                        'unlockHookStarted', 'sessionUnlockObserved'):
                if job.get(key) is True:
                    data[key] = True
            if data.get('contractRequested') and not data.get('contractRequestId'):
                # Unguessable per-generation Locker1 request ID; never the
                # generation token itself, which fences local adapter effects.
                data['contractRequestId'] = secrets.token_hex(16)
            session.write(data)
            return data
        if operation == 'contract-observe':
            # Locker1 v2 observations, fenced by request ID and the bus owner
            # that accepted the request. Presence alone never confirms secure.
            if data['snapshot']['adapter'] != 'contract' or job.get('requestId') != data.get('contractRequestId'):
                raise Refused('stale contract request')
            event = job.get('event')
            owner = job.get('owner')
            if not isinstance(owner, str) or not owner.startswith(':'):
                raise Refused('contract observation lacks a unique bus owner')
            if event == 'requested':
                version = job.get('version')
                if type(version) is not int or version < 1:
                    raise Refused('invalid contract version')
                if data.get('contractOwner') not in (None, owner):
                    data['contractFailed'] = True
                else:
                    data['contractOwner'] = owner
                    data['contractVersion'] = version
            elif data.get('contractOwner') != owner:
                raise Refused('contract owner changed')
            elif data.get('contractVersion', 1) < 2:
                raise Refused('contract version has no correlated observations')
            elif event == 'secured':
                data['contractSecured'] = True
            elif event == 'unlocked':
                if not data.get('contractSecured'):
                    raise Refused('contract unlock without secure history')
                if data['phase'] not in ('unlocking', 'settled'):
                    data['contractUnlocked'] = True
                    data['sessionUnlockObserved'] = True
            elif event == 'failed':
                data['contractFailed'] = True
            else:
                raise Refused('unknown contract observation')
            session.write(data)
            return data
        if operation == 'recover':
            # Only reset a completed authenticated transaction if its holder
            # vanished before publishing protocol teardown. Never unlock here.
            if any(not observe(record)['gone'] for record in data['units'].values()):
                raise Refused('recovery requires every old invocation to be gone')
            data['phase'] = 'fallback'
            data['authRole'] = None
            data['handoverCommitted'] = False
            data['sessionUnlockObserved'] = False
            session.write(data)
            return data
        if operation == 'settle':
            for record in data['units'].values():
                if not observe(record)['gone']:
                    raise Refused('cannot settle while an owned invocation remains')
            data['phase'] = 'settled'
            for record in [*data['units'].values(), *data.get('retiredInvocations', [])]:
                info = record.get('reportInfo')
                if info:
                    path = Path(info['path'])
                    if path.parent != session.root or not path.name.endswith('.report.json'):
                        raise Refused('invalid retired report path')
                    path.unlink(missing_ok=True)
                    record['reportRetired'] = True
            if data.get('settingsPath'):
                expected = session.root / (session.escaped + '-' + data['generation'] + '.settings.json')
                if str(expected) != data['settingsPath']:
                    raise Refused('settings input path identity mismatch')
                expected.unlink(missing_ok=True)
            session.write(data)
            return data
        raise Refused('unknown locker management operation')


class LockerEvents:
    """Subscribe before reading. File names survive atomic replacement."""

    def __init__(self, session, changed):
        import dbus
        import dbus.mainloop.glib
        from gi.repository import GLib

        self.dbus = dbus
        self.glib = GLib
        self.loop = GLib.MainLoop()
        self.session = session
        self.changed = changed
        self.pending = False
        self.failed = False
        self.processes = {}
        self.names = {session.path.name}
        self.session_removed = False
        self.logind_path = None
        self.logind_retry_source = None
        self.logind_retry_ms = 250
        dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
        self.system = dbus.SystemBus()
        self.system.add_signal_receiver(self.session_signal, signal_name='PropertiesChanged',
            dbus_interface='org.freedesktop.DBus.Properties', bus_name='org.freedesktop.login1', path_keyword='path')
        self.system.add_signal_receiver(self.session_end, signal_name='SessionRemoved',
            dbus_interface='org.freedesktop.login1.Manager', bus_name='org.freedesktop.login1',
            path='/org/freedesktop/login1')
        self.system.watch_name_owner('org.freedesktop.login1', self.logind_owner)
        self.inotify = self.watch_directory()
        self.watch_fd(self.inotify, self.files_changed)

    def call(self, bus, name, path, interface, method, signature='', args=()):
        return bus.call_blocking(name, path, interface, method, signature, args, timeout=2)

    def session_state(self):
        if self.session_removed:
            return 'closing'
        # This timer also bounds retries triggered by unrelated locker events.
        if self.logind_retry_source is not None:
            return None
        try:
            if self.logind_path is None:
                self.logind_path = self.call(self.system, 'org.freedesktop.login1', '/org/freedesktop/login1',
                    'org.freedesktop.login1.Manager', 'GetSession', 's', (self.session.session,))
            state = str(self.call(self.system, 'org.freedesktop.login1', self.logind_path,
                'org.freedesktop.DBus.Properties', 'Get', 'ss', ('org.freedesktop.login1.Session', 'State')))
        except self.dbus.DBusException:
            # No failure establishes session closure. Re-arm discovery while
            # inconclusive; in steady state the event source is the only wakeup.
            self.logind_path = None
            self.logind_retry_source = self.glib.timeout_add(self.logind_retry_ms, self.retry_logind)
            self.logind_retry_ms = min(self.logind_retry_ms * 2, 8000)
            return None
        self.logind_retry_ms = 250
        return state

    def retry_logind(self):
        self.logind_retry_source = None
        self.queue()
        return False

    def cancel_logind_retry(self):
        if self.logind_retry_source is not None:
            self.glib.source_remove(self.logind_retry_source)
            self.logind_retry_source = None

    def logind_owner(self, _owner):
        self.logind_path = None
        self.cancel_logind_retry()
        self.queue()

    def session_signal(self, iface, values, invalidated, path):
        if (iface == 'org.freedesktop.login1.Session' and path == self.logind_path
                and ('State' in values or 'State' in invalidated)):
            self.queue()

    def session_end(self, session, path):
        # The trusted manager's typed signal includes the session ID, so
        # path discovery is not a prerequisite for observing its removal.
        if session == self.session.session and self.logind_path in (None, path):
            self.session_removed = True
            self.cancel_logind_retry()
            self.queue()

    def watch_directory(self):
        libc = ctypes.CDLL(None, use_errno=True)
        fd = libc.inotify_init1(os.O_CLOEXEC | os.O_NONBLOCK)
        if fd < 0:
            raise OSError(ctypes.get_errno(), 'cannot initialize locker inotify')
        # CLOSE_WRITE (non-atomic report fixtures), MOVED_FROM/TO, DELETE,
        # DELETE_SELF, MOVE_SELF. Overflow also demands a fresh snapshot.
        if libc.inotify_add_watch(fd, os.fsencode(self.session.root), 0xFC8) < 0:
            error = ctypes.get_errno()
            os.close(fd)
            raise OSError(error, 'cannot watch the locker runtime directory')
        return fd

    def watch_fd(self, fd, callback):
        glib = self.glib
        return glib.unix_fd_add_full(glib.PRIORITY_DEFAULT, fd,
            glib.IO_IN | glib.IO_HUP | glib.IO_ERR, callback)

    def files_changed(self, fd, condition):
        if condition & (self.glib.IO_HUP | self.glib.IO_ERR):
            self.fail('locker directory watch failed')
            return False
        header = struct.Struct('iIII')
        while True:
            try:
                batch = os.read(fd, 65536)
            except BlockingIOError:
                break
            offset = 0
            while offset < len(batch):
                _, mask, _, size = header.unpack_from(batch, offset)
                offset += header.size
                name = os.fsdecode(batch[offset:offset + size].split(b'\0', 1)[0])
                offset += size
                if mask & (0x400 | 0x800 | 0x8000):  # watch lost
                    self.fail('locker runtime directory disappeared')
                    return False
                if mask & 0x4000 or name in self.names:  # queue overflow or known atomic publish
                    self.queue()
        return True

    def watch_processes(self, identities):
        keys = {(item['pid'], item['start']) for item in identities if item is not None}
        for key in self.processes.keys() - keys:
            fd, source = self.processes.pop(key)
            self.glib.source_remove(source)
            os.close(fd)
        for key in keys - self.processes.keys():
            pid, start = key
            try:
                fd = os.pidfd_open(pid)
            except ProcessLookupError:
                continue
            if not same_process({'pid': pid, 'start': start}):
                os.close(fd)
                continue

            def exited(fd, _condition, key=key):
                self.processes.pop(key)
                os.close(fd)
                self.queue()
                return False

            self.processes[key] = (fd, self.watch_fd(fd, exited))

    def fail(self, error):
        print(f'locker events: {error}', file=sys.stderr)
        self.failed = True
        self.loop.quit()

    def queue(self):
        if not self.pending:
            self.pending = True
            self.glib.idle_add(self.dispatch)

    def dispatch(self):
        self.pending = False
        try:
            self.changed()
        except (OSError, ValueError, KeyError, Refused, subprocess.SubprocessError, self.dbus.DBusException) as error:
            self.fail(error)
        return False

    def run(self):
        self.queue()
        self.loop.run()
        return int(self.failed)


SYSTEMD_NAME = 'org.freedesktop.systemd1'
SYSTEMD_PATH = '/org/freedesktop/systemd1'


class UnitEvents:
    def __init__(self, events, session):
        self.events = events
        self.bus = events.dbus.SessionBus()
        self.names = {session.name(role) for role in ('real', 'emergency', 'prehook', 'lockhook', 'unlockhook')}
        self.paths = set()
        for member in ('UnitNew', 'UnitRemoved'):
            self.bus.add_signal_receiver(self.unit_event, signal_name=member,
                dbus_interface=SYSTEMD_NAME + '.Manager', bus_name=SYSTEMD_NAME, path=SYSTEMD_PATH)
        self.bus.add_signal_receiver(self.properties_changed, signal_name='PropertiesChanged',
            dbus_interface='org.freedesktop.DBus.Properties', bus_name=SYSTEMD_NAME, path_keyword='path')
        self.call(SYSTEMD_PATH, SYSTEMD_NAME + '.Manager', 'Subscribe')

    def call(self, path, interface, method, signature='', args=()):
        return self.events.call(self.bus, SYSTEMD_NAME, path, interface, method, signature, args)

    def unit_event(self, name, _path):
        if name in self.names:
            self.events.queue()

    def properties_changed(self, _iface, values, invalidated, path):
        if path in self.paths and any(key in values or key in invalidated for key in FIELDS):
            self.events.queue()

    def status(self, name):
        try:
            path = self.call(SYSTEMD_PATH, SYSTEMD_NAME + '.Manager', 'GetUnit', 's', (name,))
            self.paths.add(path)
            get = 'org.freedesktop.DBus.Properties'
            values = self.call(path, get, 'GetAll', 's', (SYSTEMD_NAME + '.Unit',))
            values.update(self.call(path, get, 'GetAll', 's', (SYSTEMD_NAME + '.Service',)))
        except self.events.dbus.DBusException as error:
            if error.get_dbus_name() not in (SYSTEMD_NAME + '.NoSuchUnit', 'org.freedesktop.DBus.Error.UnknownObject'):
                raise
            values = {}
        identity = bytes(values.get('InvocationID', ())).hex()
        values['InvocationID'] = identity if identity.strip('0') else ''
        return {key: str(values.get(key, '')) for key in FIELDS}


def watch_update(previous, current):
    """A fresh monotonic sample alone isn't a different observation."""
    facts = {key: value for key, value in current.items() if key != 'now'}
    return facts, facts != previous


def watch_generation(session_id, generation):
    session = Session(session_id)
    previous = None
    pending_syncs = []

    def publish():
        nonlocal previous
        if events.session_state() == 'closing':
            print(json.dumps({'event': 'closing', 'generation': generation}), flush=True)
            events.loop.quit()
            return
        with session.locked() as data:
            if not data or data['generation'] != generation:
                events.loop.quit()
                return
            units.paths.clear()
            records = data['units'].values()
            events.names = {session.path.name, *(Path(record['reportInfo']['path']).name
                for record in records if record.get('reportInfo'))}
            # Subscribe to exact client/descendant death before refreshing the
            # protocol outcome, even when systemd's unit remains active.
            events.watch_processes([item for record in records for item in
                [record.get('clientIdentity'), *record.get('members', []),
                 *cgroup_members(record['identity']['ControlGroup'])]])
            view = inspect(session, data, units.status)
        previous, changed = watch_update(previous, view)
        if changed or pending_syncs:
            print(json.dumps({'event': 'snapshot', 'generation': generation, 'value': view,
                'sync': pending_syncs[-1] if pending_syncs else None}, separators=(',', ':')), flush=True)
        pending_syncs.clear()
        if view['descriptor']['phase'] == 'settled':
            events.loop.quit()

    events = LockerEvents(session, publish)
    units = UnitEvents(events, session)
    buffer = b''

    def receive(fd, condition):
        nonlocal buffer
        if condition & events.glib.IO_IN:
            chunk = os.read(fd, 4096)
            if chunk:
                buffer += chunk
                while b'\n' in buffer:
                    line, buffer = buffer.split(b'\n', 1)
                    if line.isdigit() and len(line) <= 12:
                        pending_syncs.append(int(line))
                events.queue()
                return True
        events.loop.quit()
        return False

    events.watch_fd(sys.stdin.fileno(), receive)
    return events.run()


def run_unit(args):
    session = Session(os.environ['ATMOSPHERA_LOCK_SESSION'])
    role = os.environ['ATMOSPHERA_LOCK_ROLE']
    # Launch records identity while holding this same lock. A cancellation or
    # authentication that wins before exec fences off the late systemd job.
    with session.locked(args.generation) as data:
        record = data['units'].get(role)
        if not record or data['phase'] == 'settled' or (data['phase'] == 'unlocking' and role != 'unlockhook') or record['retire']:
            return 0
        if record['identity']['InvocationID'] != os.environ.get('INVOCATION_ID'):
            raise Refused('wrapper invocation does not match its launch record')
    child = subprocess.Popen(args.command)
    result = 0
    expiry = None

    def check():
        nonlocal result, expiry
        with session.locked(args.generation) as data:
            record = data['units'][role]
            members = [p for p in cgroup_members(record['identity']['ControlGroup']) if p['pid'] != os.getpid()]
            events.watch_processes(members)
            if child.poll() is not None:
                if not members:
                    result = child.returncode
                    events.loop.quit()
                    return
                # A descendant may fork just before it exits. A membership
                # snapshot whose processes all died is not proof of an empty
                # cgroup; rescan rather than losing the newly forked child.
                if not any(same_process(member) for member in members):
                    events.queue()
            # Once a grant has escaped the wrapper, the client may already be
            # secure before publishing that fact. Never turn startup expiry
            # into an active-lock lifetime. The owner resolves in-flight fate.
            deadline = args.deadline if not record['grant'] and not record.get('everSecure') else None
            expired = deadline is not None and time.monotonic() >= deadline
            cancelled = (record['retire'] and not record.get('everSecure')) or data['phase'] == 'settled'
        if expired or cancelled or events.session_state() == 'closing':
            command(['systemctl', '--user', 'stop', '--no-block', session.name(role)])
            return
        if expiry is not None:
            events.glib.source_remove(expiry)
            expiry = None
        if deadline is not None:
            def expire():
                nonlocal expiry
                expiry = None
                events.queue()
                return False

            expiry = events.glib.timeout_add(max(1, int((deadline - time.monotonic()) * 1000) + 1), expire)

    events = LockerEvents(session, check)
    # An owned, unreaped direct child has a pin even if it exited during setup.
    # Its pidfd is separate from later exact descendant lifetimes.
    child_fd = os.pidfd_open(child.pid)
    def child_exited(fd, _condition):
        os.close(fd)
        events.queue()
        return False

    events.watch_fd(child_fd, child_exited)
    return events.run() or result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='mode', required=True)
    sub.add_parser('manage')
    watcher = sub.add_parser('watch')
    watcher.add_argument('session')
    watcher.add_argument('generation')
    sub.add_parser('prepare-report')
    retire = sub.add_parser('retire-report')
    retire.add_argument('path')
    wrapper = sub.add_parser('run')
    wrapper.add_argument('--generation', required=True)
    wrapper.add_argument('--deadline', required=True)
    wrapper.add_argument('--command-encoded')
    wrapper.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        if args.mode == 'prepare-report':
            identity, prefix = standalone_report_owner()
            info = prepare_report(prefix)
            info.update(schema=1, identity=identity, session=graphical_session(), generation='', role='standalone',
                invocation=os.environ.get('INVOCATION_ID', ''))
            print(json.dumps({'ok': True, 'value': info}, separators=(',', ':')))
            return 0
        if args.mode == 'retire-report':
            if args.path:
                # Only the calling standalone client's own process generation.
                _, prefix = standalone_report_owner()
                path = Path(args.path)
                if (path.parent != runtime_root() or not path.name.startswith(prefix + '-')
                        or not path.name.endswith('.report.json')):
                    raise Refused('not this standalone client\'s report')
                path.unlink(missing_ok=True)
            print(json.dumps({'ok': True, 'value': None}, separators=(',', ':')))
            return 0
        if args.mode == 'watch':
            return watch_generation(args.session, args.generation)
        if args.mode == 'run':
            args.deadline = None if args.deadline == 'none' else float(args.deadline)
            if args.command_encoded is not None:
                if args.command:
                    raise Refused('wrapper command has two transports')
                args.command = ['sh', '-c', os.fsdecode(base64.b64decode(args.command_encoded, validate=True))]
            if args.command and args.command[0] == '--':
                args.command.pop(0)
            return run_unit(args)
        value = manage(json.load(sys.stdin))
        print(json.dumps({'ok': True, 'value': value}, separators=(',', ':')))
        return 0
    except (OSError, ValueError, KeyError, Refused, subprocess.SubprocessError) as error:
        print(json.dumps({'ok': False, 'error': str(error)}, separators=(',', ':')))
        return 1


if __name__ == '__main__':
    sys.exit(main())
