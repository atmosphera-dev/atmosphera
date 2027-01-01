#!/usr/bin/env python3
"""Behavioral checks of session admission, ownership and migration."""
from contextlib import contextmanager, redirect_stderr
from dataclasses import replace
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
import json
import os
from pathlib import Path
import runpy
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

session_dir = Path(__file__).resolve().parents[1] / 'python/src/session'
sys.path.insert(0, str(session_dir))
from helper_session import AdmissionError, Compositor, DisplayUnavailable, Request, display_socket, compositor_peer
from helper_session import (ProfileMissing, ProfilePaths, ProfileUnavailable, SessionProfile, capture_environment,
                            helper_environment, program_path, request_admission, route_for, select_route, session_profile)
import helper_fcitx
from helper_fcitx import Owner, accept_bus_owner, classify_owner, startup_conflicts
from helper_autostart import niri_shell_spawn, suppress_xdg_fcitx

entry_spec = spec_from_file_location('session_helpers', session_dir / 'session-helpers.py')
entry = module_from_spec(entry_spec)
entry_spec.loader.exec_module(entry)


class BindingsApplyTests(unittest.TestCase):
    def test_tty_deploys_without_starting_xremap_and_refreshes_an_active_unit(self):
        source = Path(__file__).resolve().parents[2]
        for initial, mode, state_after, commands, succeed in (
                ('inactive', 'offline', 'inactive', [], True),
                ('inactive', 'tty', 'inactive', [], True),
                ('active', 'tty', 'active', ['try-restart'], True),
                ('inactive', 'graphical', 'active', ['restart'], True),
                ('inactive', 'graphical', 'inactive', ['restart'], False)):
            with self.subTest(initial=initial, mode=mode, after=state_after), tempfile.TemporaryDirectory() as work:
                root = Path(work)
                systemctl = root / 'systemctl'
                systemctl.write_text('''#!/usr/bin/env bash
[[ $1 = --user ]] || exit 99
case "$2:$5" in
  show:LoadState) echo loaded ;;
  show:ActiveState) if [[ -e $STATE ]]; then cat "$STATE"; else echo "$INITIAL"; fi ;;
  restart:|try-restart:) echo "$2" >> "$CALLS"; echo "$AFTER" > "$STATE" ;;
  *) exit 99 ;;
esac
''')
                systemctl.chmod(0o755)
                calls = root / 'calls'
                calls.touch()
                config = root / 'profile' if mode != 'offline' else root / 'caller'
                env = dict(os.environ, PATH=f'{root}:{os.environ["PATH"]}', HOME=work, XDG_CONFIG_HOME=str(root / 'caller'),
                           ATMOSPHERA_SHELL_DIR=str(source), ATMOSPHERA_APPLY_MODE=mode,
                           ATMOSPHERA_APPLY_CONFIG_HOME=str(config), ATMOSPHERA_APPLY_SETTINGS_FILE=str(root / 'alternate.json'),
                           ATMOSPHERA_APPLY_OVERRIDES_DIR=str(root / 'overlays'),
                           STATE=str(root / 'state'), CALLS=str(calls), INITIAL=initial, AFTER=state_after)
                script = ['bash', source / 'Scripts/bash/atmosphera-bindings-apply', '--apply-with-profile', '--environment', 'macos']
                isolated = None
                if Path('/etc/keyd').is_dir():
                    # Hide the guest's real keyd layer; the test never writes into it.
                    if not shutil.which('unshare'):
                        self.skipTest('unshare required to isolate the real /etc/keyd')
                    keyd = root / 'keyd'
                    keyd.mkdir()
                    isolated = root / 'isolated'
                    script = ['unshare', '--user', '--map-root-user', '--mount', 'bash', '-ec',
                              'mount --bind "$1" /etc/keyd; : > "$2"; shift 2; exec "$@"',
                              'fixture', keyd, isolated, *script]
                result = subprocess.run(script, env=env, text=True, capture_output=True, timeout=20)
                if isolated is not None and not isolated.is_file():
                    self.skipTest(f'cannot isolate the real /etc/keyd: {result.stderr.strip()}')
                self.assertEqual(result.returncode == 0, succeed, result.stderr)
                self.assertEqual(calls.read_text().splitlines(), commands)
                for relative in ('niri/atmosphera-shortcuts-macos.kdl', 'xremap/atmosphera-xremap.yml',
                                 'xremap/atmosphera-xremap-niri.yml'):
                    self.assertTrue((config / relative).is_file(), result.stderr)
                self.assertEqual((config / 'zed/keymap.json').is_file(), succeed)
                if mode != 'offline':
                    self.assertFalse((root / 'caller').exists())

    def test_xremap_gets_the_niri_maps_only_on_niri_and_only_deployed_files(self):
        shared, niri = 'atmosphera-xremap.yml', 'atmosphera-xremap-niri.yml'
        for compositor, deployed, expected in (
                ('niri', [shared, niri], [shared, niri]), ('niri', [shared], [shared]), ('niri', [niri], []),
                ('niri', [], []), ('Hyprland', [shared, niri], [shared])):
            with self.subTest(compositor=compositor, deployed=deployed), tempfile.TemporaryDirectory() as config:
                folder = Path(config) / 'xremap'
                folder.mkdir()
                for name in deployed:
                    (folder / name).touch()
                request = Request(replace(RouteTests.niri, name=compositor), 'managed')
                profile = SessionProfile(request, ProfilePaths('/settings.json', '/overlays', config), {})
                with (patch.object(entry, 'session_profile', return_value=profile),
                      patch.object(entry.os, 'execve') as execute):
                    entry.exec_xremap('/usr/bin/xremap')
                arguments = [call.args[1] for call in execute.call_args_list]
                self.assertEqual(arguments, [['/usr/bin/xremap', '--watch=device', '--watch=config',
                                              *(str(folder / name) for name in expected)]] if expected else [])

    def test_graphical_apply_pins_generation_then_holds_lock_through_restart(self):
        request = Request(RouteTests.niri, 'managed')
        profile = SessionProfile(request, ProfilePaths('/elsewhere/settings.json', '/overlays', '/graphical'), {})
        events = []

        @contextmanager
        def locked():
            events.append('lock')
            try:
                yield
            finally:
                events.append('unlock')

        def checked(expected):
            self.assertEqual(expected, request)
            events.append('check-generation')
            return profile

        def deploy(_command, *, env, timeout):
            self.assertEqual(env['ATMOSPHERA_APPLY_CONFIG_HOME'], '/graphical')
            self.assertEqual(env['ATMOSPHERA_APPLY_SETTINGS_FILE'], '/elsewhere/settings.json')
            self.assertEqual(env['ATMOSPHERA_APPLY_OVERRIDES_DIR'], '/overlays')
            events.append('deploy-and-restart')
            return subprocess.CompletedProcess([], 0)

        with (patch.object(entry, 'caller_request', side_effect=lambda: events.append('pin') or request),
              patch.object(entry, 'serialize_requests', locked),
              patch.object(entry, 'session_profile', side_effect=checked),
              patch.object(entry, 'call', side_effect=lambda *_: events.append('start-lifetime')),
              patch.object(entry.subprocess, 'run', side_effect=deploy)):
            self.assertEqual(entry.run_bindings_apply(['deploy']), 0)
        self.assertEqual(events, ['pin', 'lock', 'check-generation', 'start-lifetime',
                                  'check-generation', 'deploy-and-restart', 'unlock'])

    def test_waiting_old_cli_never_deploys_after_handoff(self):
        events = []
        request = Request(RouteTests.niri, 'managed')
        active = request

        @contextmanager
        def lock_after_handoff():
            nonlocal active
            active = replace(active, compositor=replace(active.compositor, start=101))
            events.append('handoff')
            yield

        def read(expected):
            self.assertEqual(expected, request)
            events.append('check')
            if active != expected:
                raise ProfileUnavailable('replaced')

        with (patch.object(entry, 'caller_request', side_effect=lambda: events.append('pin') or request),
              patch.object(entry, 'serialize_requests', lock_after_handoff),
              patch.object(entry, 'session_profile', side_effect=read),
              patch.object(entry, 'call') as call, patch.object(entry.subprocess, 'run') as run):
            with self.assertRaisesRegex(ProfileUnavailable, 'replaced'):
                entry.run_bindings_apply(['deploy'])
        self.assertEqual(events, ['pin', 'handoff', 'check'])
        call.assert_not_called()
        run.assert_not_called()

    def test_shell_off_graphical_provisioning_is_file_only(self):
        request = Request(RouteTests.niri, 'direct')
        with (patch.object(entry, 'caller_request', return_value=request),
              patch.object(entry, 'serialize_requests'),
              patch.object(entry, 'session_profile', side_effect=ProfileMissing('no profile')),
              patch.object(entry, 'systemd_properties', return_value={'ActiveState': 'inactive'}) as properties,
              patch.object(entry, 'validate_request') as validate,
              patch.object(entry, 'call') as call, patch.object(entry.subprocess, 'run') as run):
            run.return_value.returncode = 0
            self.assertEqual(entry.run_bindings_apply(['deploy']), 0)
            properties.return_value = {'ActiveState': 'active'}
            with self.assertRaises(ProfileMissing):
                entry.run_bindings_apply(['deploy'])
        validate.assert_called_once_with(request)
        run.assert_called_once()
        self.assertEqual(run.call_args.kwargs['env']['ATMOSPHERA_APPLY_MODE'], 'offline')
        call.assert_not_called()


class RouteTests(unittest.TestCase):
    niri = Compositor('/run/user/1000/wayland-1', 'niri', 31, 100, '/niri.service')

    def test_requires_verified_compositor(self):
        self.assertIsNone(select_route(None, 'inactive', 0))
        self.assertIsNone(select_route(None, 'active', 31))

    def test_managed_requires_same_compositor(self):
        self.assertEqual(select_route(self.niri, 'active', 31), 'managed')
        self.assertIsNone(select_route(self.niri, 'active', 99))
        self.assertIsNone(select_route(self.niri, 'deactivating', 31))

    def test_direct_does_not_start_or_borrow_graphical_target(self):
        direct = replace(self.niri, cgroup='/session-2.scope')
        self.assertEqual(select_route(direct, 'inactive', 0), 'direct')
        self.assertEqual(select_route(replace(direct, name='mango'), 'inactive', 0), 'direct')
        self.assertIsNone(select_route(direct, 'active', 0))
        self.assertIsNone(select_route(self.niri, 'inactive', 31))

    @patch('helper_session.runtime_dir', return_value=Path('/run/user/1000'))
    @patch('helper_session.call', return_value='WAYLAND_DISPLAY=wayland-1\n')
    @patch('helper_session.systemd_properties')
    @patch('helper_session.compositor_peer')
    def test_managed_hyprland_requires_both_active_targets_and_the_same_peer(self, peer, properties, _call, _runtime):
        hypr = replace(self.niri, name='Hyprland', cgroup='/session-2.scope')
        for graphical, target, pid, expected in (
                ('active', 'active', hypr.pid, 'managed'),
                ('active', 'active', 99, None),
                ('active', 'activating', hypr.pid, None),
                ('active', 'activating', 99, None),
                ('active', 'deactivating', hypr.pid, None),
                ('inactive', 'active', hypr.pid, None),
                ('inactive', 'activating', hypr.pid, None),
                ('inactive', 'inactive', hypr.pid, 'direct')):
            with self.subTest(graphical=graphical, target=target, peer_pid=pid):
                properties.side_effect = [{'ActiveState': graphical}, {'ActiveState': target}]
                peer.return_value = replace(hypr, pid=pid)
                self.assertEqual(route_for(hypr), expected)

    @patch('helper_session.runtime_dir', return_value=Path('/run/user/1000'))
    @patch('helper_session.call', return_value='WAYLAND_DISPLAY=wayland-1\n')
    @patch('helper_session.systemd_properties')
    @patch('helper_session.compositor_peer')
    def test_hyprland_without_a_target_uses_the_verified_compositor_lifetime(self, peer, properties, _call, _runtime):
        hypr = replace(self.niri, name='Hyprland', cgroup='/session-2.scope')
        peer.return_value = hypr
        for graphical, expected in (('inactive', 'direct'), ('active', None)):
            with self.subTest(graphical=graphical):
                properties.side_effect = lambda unit, *_: {
                    'graphical-session.target': {'ActiveState': graphical},
                    'hyprland-session.target': {'ActiveState': 'inactive', 'LoadState': 'not-found'},
                }[unit]
                self.assertEqual(route_for(hypr), expected)
        peer.assert_not_called()


class HyprlandSetupTests(unittest.TestCase):
    def test_all_managed_startup_paths_wait_for_activation_environment(self):
        self.check_startup_paths('loaded')

    def test_missing_or_masked_vendor_target_generates_direct_startup(self):
        for load in ('not-found', 'masked'):
            self.check_startup_paths(load)

    def check_startup_paths(self, load):
        source = Path(__file__).resolve().parents[2]
        vendor = load == 'loaded'
        for suffix in ('conf', 'lua'):
            for imported in (True, False):
                with self.subTest(vendor=vendor, suffix=suffix, imported=imported), tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    config = root / f'hyprland.{suffix}'
                    config.touch()
                    for name, script in (
                            ('systemctl', '''case "$2" in
  show)
    load=loaded
    if [ "$3" = hyprland-session.target ]; then load=$VENDOR_LOAD; fi
    case "$*" in *--value*) echo "$load";; *) echo "LoadState=$load";; esac;;
  add-wants) echo "$3" > "$CALLS.wants";;
  start) echo "start $4" >> "$CALLS";;
esac'''),
                            ('dbus-update-activation-environment', 'echo import >> "$CALLS"; exit "$IMPORT_STATUS"')):
                        path = root / name
                        path.write_text(f'#!/bin/sh\n{script}\n')
                        path.chmod(0o755)
                    calls = root / 'calls'
                    env = dict(os.environ, PATH=f'{root}:{os.environ["PATH"]}', HOME=tmp, XDG_CONFIG_HOME=tmp,
                               HYPRLAND_CONFIG=str(config), HYPRLAND_INSTANCE_SIGNATURE='fixture',
                               CALLS=str(calls), IMPORT_STATUS='0' if imported else '1',
                               VENDOR_LOAD=load)
                    subprocess.run(['bash', source / 'Scripts/bash/atmosphera-hypr-setup'], env=env,
                                   check=True, capture_output=True, timeout=20)
                    lines = (root / f'atmosphera.{suffix}').read_text().splitlines()
                    if suffix == 'conf':
                        prefix, ending = 'exec-once = ', ''
                    else:
                        # Lua config evaluation can run before Wayland accepts clients
                        # and can run again on reload. Require the exec-once event.
                        self.assertFalse(any(line.startswith('hl.exec_cmd(') for line in lines))
                        prefix = 'hl.on("hyprland.start", function() hl.exec_cmd("'
                        ending = '") end)'
                    commands = [line[len(prefix):].removesuffix(ending) for line in lines
                                if line.startswith(prefix)]
                    if not vendor:
                        self.assertFalse(calls.exists())
                        self.assertFalse((root / 'calls.wants').exists())
                        self.assertEqual(commands, ['atmosphera'])
                        continue
                    expected = ['import', 'start hyprland-session.target'] if imported else ['import']
                    self.assertEqual((root / 'calls.wants').read_text().strip(), 'hyprland-session.target')
                    live = calls.read_text().splitlines()
                    calls.unlink()
                    for command in commands:
                        subprocess.run(['sh', '-c', command], env=env, timeout=5)
                    self.assertEqual((live, len(commands), calls.read_text().splitlines()), (expected, 1, expected))


class EnvironmentTests(unittest.TestCase):
    direct = Request(replace(RouteTests.niri, cgroup='/session-2.scope'), 'direct')

    @patch('helper_session.compositor_peer')
    @patch('helper_session.process_environment')
    @patch('helper_session.validate_request')
    def test_direct_environment_uses_only_the_live_compositor_generation(self, validate, read, peer):
        read.return_value = {'XDG_SESSION_ID': '2', 'XDG_CONFIG_HOME': '/test/niri-config',
                             'LANG': 'ja_JP.UTF-8', 'NIRI_SOCKET': '/stale', 'WAYLAND_DISPLAY': 'stale',
                             'PATH': '/other-bin', 'SSH_AUTH_SOCK': '/another-agent'}
        peer.return_value = replace(self.direct.compositor, socket='/run/user/1000/niri.wayland-1.31.sock')
        base = {'PATH': '/packaged-bin', 'XDG_CONFIG_HOME': '/shell-profile', 'XDG_SESSION_ID': 'old', 'DISPLAY': ':1',
                'WAYLAND_SOCKET': '2', 'NIRI_SOCKET': '/stale', 'HYPRLAND_INSTANCE_SIGNATURE': 'old'}
        captured = capture_environment(self.direct, base)
        profile = SessionProfile(self.direct, ProfilePaths('/settings.json', '/settings', '/shell-profile'), captured)
        env = helper_environment(profile, dict(base, XDG_CONFIG_DIRS='/stale', PATH='/packaged-bin'))
        self.assertEqual(env, {'PATH': '/packaged-bin', 'XDG_SESSION_ID': '2',
                               'WAYLAND_DISPLAY': '/run/user/1000/wayland-1',
                               'NIRI_SOCKET': '/run/user/1000/niri.wayland-1.31.sock',
                               'XDG_CONFIG_HOME': '/shell-profile', 'LANG': 'ja_JP.UTF-8'})
        self.assertEqual(base['XDG_SESSION_ID'], 'old')
        read.assert_called_once_with(31)
        peer.assert_called_once_with(Path(env['NIRI_SOCKET']))
        self.assertEqual(validate.call_count, 2)

    @patch('helper_session.compositor_peer')
    @patch('helper_session.process_environment', return_value={})
    @patch('helper_session.validate_request')
    def test_direct_environment_refuses_another_niri_ipc_peer(self, _validate, _read, peer):
        peer.return_value = replace(self.direct.compositor, start=99)
        with self.assertRaisesRegex(AdmissionError, 'same compositor'):
            capture_environment(self.direct, {})

    @patch('helper_session.call')
    @patch('helper_session.process_environment', return_value={})
    @patch('helper_session.validate_request')
    def test_direct_hyprland_provides_only_the_admitted_instance(self, validate, _read, call):
        hypr = replace(self.direct, compositor=replace(self.direct.compositor, name='Hyprland'))
        unrelated = [{'pid': 88, 'wl_socket': 'wayland-1', 'instance': 'stale'},
                     {'pid': 31, 'wl_socket': 'wayland-9', 'instance': 'wrong-display'}]
        match = {'pid': 31, 'wl_socket': 'wayland-1', 'instance': 'abcd_1_2'}
        base = {'HYPRLAND_INSTANCE_SIGNATURE': 'stale', 'PATH': '/packaged-bin'}
        call.return_value = json.dumps(unrelated + [match])
        env = capture_environment(hypr, base)
        self.assertEqual(env['HYPRLAND_INSTANCE_SIGNATURE'], match['instance'])
        call.assert_called_once_with('hyprctl', '-j', 'instances')
        self.assertEqual(validate.call_count, 2)
        for entries in (unrelated, [match, dict(match, instance='abcd_1_3')]):
            call.return_value = json.dumps(entries)
            with self.assertRaisesRegex(AdmissionError, 'Hyprland instance'):
                capture_environment(hypr, base)


class AdmissionTests(unittest.TestCase):
    new = replace(RouteTests.niri, name='mango', cgroup='/session-3.scope')
    old = Request(replace(new, socket='/run/user/1000/wayland-0', pid=17, start=50), 'direct')
    paths = {'settings_file': '/elsewhere/preferences.json', 'overrides_dir': '/shell/settings', 'config_home': '/shell'}

    def admit(self, states, previous, *, old_peer=None, extra_env=None):
        events = []

        def properties(unit, *names):
            self.assertEqual((unit, names), ('atmosphera-session-helpers.service', ('ActiveState',)))
            return {'ActiveState': next(states)}

        def peer(path, *, defer_missing=False):
            if str(path) == self.new.socket:
                return self.new
            if old_peer is not None:
                return old_peer
            raise ConnectionRefusedError(path)

        def read_record():
            writes = [json.dumps(event[1]) for event in events if event[0] == 'write']
            if writes:
                return writes[-1]
            if previous is None or previous.compositor != self.new:
                raise FileNotFoundError()
            return json.dumps({'compositor': previous.compositor.__dict__, 'route': previous.route,
                               'paths': self.paths, 'environment': {'WAYLAND_DISPLAY': self.new.socket,
                                                                     'XDG_CONFIG_HOME': '/shell'}})

        class Record:
            read_text = staticmethod(read_record)

        with (patch('helper_session.display_socket', return_value=Path(self.new.socket)),
              patch('helper_session.compositor_peer', side_effect=peer),
              patch('helper_session.route_for', return_value='direct'),
              patch('helper_session.systemd_properties', side_effect=properties),
              patch('helper_session.read_request', return_value=previous) as read,
              patch('helper_session.request_path', return_value=Record()),
              patch('helper_session.capture_environment', return_value={'WAYLAND_DISPLAY': self.new.socket,
                                                                         **(extra_env or {})}),
              patch('helper_session.atomic_text', side_effect=lambda path, body: events.append(('write', json.loads(body)))),
              patch('helper_session.call', side_effect=lambda *argv: events.append(tuple(argv[2:])))):
            try:
                return request_admission(self.paths).request, events, read.call_count
            except AdmissionError as error:
                return error, events, read.call_count

    def test_stops_retiring_generation_before_writing_new_request(self):
        for state, peer in (('deactivating', self.old.compositor), ('active', None)):
            with self.subTest(state=state):
                result, events, reads = self.admit(iter([state, 'inactive']), self.old, old_peer=peer)
                self.assertEqual(result, Request(self.new, 'direct'))
                self.assertEqual([event[0] for event in events], ['stop', 'write', 'start'])
                self.assertEqual(events[1][1]['compositor']['pid'], self.new.pid)
                self.assertEqual(reads, 1)

    def test_live_owner_and_unfinished_stop_do_not_lose_the_request(self):
        error, events, _ = self.admit(iter(['active']), self.old, old_peer=self.old.compositor)
        self.assertIsInstance(error, AdmissionError)
        self.assertEqual(events, [])
        error, events, _ = self.admit(iter(['deactivating', 'deactivating']), self.old)
        self.assertIsInstance(error, AdmissionError)
        self.assertEqual([event[0] for event in events], ['stop'])

    def test_first_request_writes_once_and_same_live_generation_is_idempotent(self):
        request = Request(self.new, 'direct')
        for state, expected, reads in (('inactive', ['write', 'start'], 0), ('active', ['start'], 1)):
            with self.subTest(state=state):
                result, events, count = self.admit(iter([state]), request if state == 'active' else None)
                self.assertEqual(result, request)
                self.assertEqual([event[0] for event in events], expected)
                self.assertEqual(count, reads)

    def test_replacement_can_update_environment_without_changing_settings_paths(self):
        request = Request(self.new, 'direct')
        result, events, _ = self.admit(iter(['active']), request, extra_env={'XDG_DATA_HOME': '/new-data'})
        self.assertEqual(result, request)
        self.assertEqual([event[0] for event in events], ['write', 'start'])
        self.assertEqual(events[0][1]['environment']['XDG_DATA_HOME'], '/new-data')

    def test_only_absent_or_refused_calling_display_defers(self):
        with (tempfile.TemporaryDirectory() as work, socket.socket(socket.AF_UNIX) as server,
              patch.dict(os.environ, XDG_RUNTIME_DIR=work, WAYLAND_DISPLAY='wayland-1', WAYLAND_SOCKET='')):
            path = display_socket()
            with self.assertRaises(DisplayUnavailable):
                compositor_peer(path, defer_missing=True)
            server.bind(os.fspath(path))
            with self.assertRaises(DisplayUnavailable):
                compositor_peer(path, defer_missing=True)
            server.listen()
            with self.assertRaisesRegex(AdmissionError, 'Unsupported Wayland peer'):
                compositor_peer(path, defer_missing=True)
            with patch.dict(os.environ, WAYLAND_DISPLAY='', WAYLAND_SOCKET='9'):
                with self.assertRaises(AdmissionError) as error:
                    display_socket()
                self.assertNotIsInstance(error.exception, DisplayUnavailable)
            with patch.dict(os.environ, WAYLAND_DISPLAY='../wayland-1'):
                with self.assertRaises(AdmissionError) as error:
                    display_socket()
                self.assertNotIsInstance(error.exception, DisplayUnavailable)


class OwnerTests(unittest.TestCase):
    legacy = Owner(':1.9', 12, 30, '/usr/bin/fcitx5', 1000,
                   '/app.slice/dbus-:1.2-org.fcitx.Fcitx5@0.service', '', '')

    def classify(self, owner, **kwargs):
        return classify_owner(owner, RouteTests.niri, uid=1000, executable='/usr/bin/fcitx5',
                              competing_display=kwargs.get('competing_display', False))

    def test_only_old_exact_broker_owner_without_a_live_display_is_stale(self):
        self.assertEqual(self.classify(None), 'absent')
        self.assertEqual(self.classify(self.legacy), 'stale')
        for changes in ({'uid': 1002}, {'executable': '/home/tester/bin/fcitx5'},
                        {'start': 100}, {'wayland': 'wayland-1'}, {'display': ':0'},
                        {'cgroup': '/app.slice/my-fcitx5.service'},
                        {'cgroup': self.legacy.cgroup + '/nested.scope'}):
            with self.subTest(changes=changes):
                self.assertEqual(self.classify(replace(self.legacy, **changes)), 'external')
        self.assertEqual(self.classify(self.legacy, competing_display=True), 'external')

    def test_new_display_after_invocation_recheck_prevents_retirement(self):
        order = []

        def properties(_unit, *names):
            order.append(names)
            values = {'MainPID': str(self.legacy.pid), 'ControlGroup': self.legacy.cgroup,
                      'InvocationID': 'old-invocation'}
            return {name: values[name] for name in names}

        def competing(_compositor):
            order.append('display')
            return ('InvocationID',) in order

        with (patch('helper_fcitx.current_owner', return_value=self.legacy),
              patch('helper_fcitx.current_owner_name', return_value=None),
              patch('helper_fcitx.os.getuid', return_value=self.legacy.uid),
              patch('helper_fcitx.systemd_properties', side_effect=properties),
              patch('helper_fcitx.competing_display', side_effect=competing),
              patch('helper_fcitx.call') as call):
            with self.assertRaisesRegex(AdmissionError, 'display'):
                accept_bus_owner(RouteTests.niri, self.legacy.executable)
        call.assert_not_called()
        self.assertEqual(order, ['display', ('MainPID', 'ControlGroup', 'InvocationID'), ('InvocationID',), 'display'])

    def test_first_install_redirect_observes_the_current_permission(self):
        from helper_fcitx import admit_then_redirect

        request = Request(RouteTests.niri, 'managed')
        with tempfile.TemporaryDirectory() as work:
            permission = Path(work) / 'admission.json'
            redirect = Path(work) / 'redirect.service'
            events = []

            def publish(path, enabled):
                self.assertEqual((path, enabled), (redirect, True))
                self.assertEqual(json.loads(permission.read_text()), {
                    'executable': '/usr/bin/fcitx5', 'generation': request.compositor.start,
                    'socket': request.compositor.socket, 'pid': request.compositor.pid, 'route': 'managed'})
                events.append('activate')

            with (patch('helper_fcitx.permission_path', return_value=permission),
                  patch('helper_fcitx.redirect_path', return_value=redirect),
                  patch('helper_fcitx.accept_bus_owner', side_effect=lambda *_: events.append('owner')),
                  patch('helper_fcitx.validate_request', side_effect=lambda *_: events.append('generation')),
                  patch('helper_fcitx.reconcile_redirect', side_effect=publish)):
                admit_then_redirect(request, '/usr/bin/fcitx5')
            self.assertEqual(events, ['owner', 'generation', 'activate'])

    @patch('helper_fcitx.competing_display', return_value=False)
    @patch('helper_fcitx.os.getuid', return_value=1000)
    @patch('helper_fcitx.systemd_properties')
    @patch('helper_fcitx.current_owner')
    def test_wrapped_managed_owner_is_identified_by_its_unit_and_generation(self, current, properties, _uid, _display):
        compositor = RouteTests.niri
        owner = replace(self.legacy, executable='/store/libexec/.fcitx5-wrapped', start=101,
                        cgroup='/app.slice/atmosphera-fcitx5.service', wayland=compositor.socket)
        current.return_value = owner
        properties.return_value = {'MainPID': str(owner.pid), 'ControlGroup': owner.cgroup}
        accept_bus_owner(compositor, '/store/bin/fcitx5')
        for field in ('uid', 'start', 'wayland', 'pid', 'cgroup'):
            wrong = {'uid': 1001, 'start': 99, 'wayland': '/run/user/1000/wayland-2', 'pid': 20,
                     'cgroup': '/other/atmosphera-fcitx5.service'}
            with self.subTest(field=field):
                current.return_value = replace(owner, **{field: wrong[field]})
                with self.assertRaisesRegex(AdmissionError, 'another launcher'):
                    accept_bus_owner(compositor, '/store/bin/fcitx5')


class ProgramTests(unittest.TestCase):
    """Real processes behind a real socket: the kernel marks the link of a running program whose file is gone."""
    server = """import socket, sys
with socket.socket(socket.AF_UNIX) as server:
    server.bind(sys.argv[1])
    server.listen()
    print('ready', flush=True)
    sys.stdin.read()
"""

    @contextmanager
    def program(self, name):
        with tempfile.TemporaryDirectory() as work:
            directory = Path(work).resolve()
            file, display = directory / name, directory / 'wayland-1'
            shutil.copy(Path(sys.executable).resolve(), file)
            env = dict(os.environ, PYTHONHOME=f'{sys.base_prefix}:{sys.base_exec_prefix}')
            with subprocess.Popen([file, '-c', self.server, display], env=env, text=True,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
                try:
                    self.assertEqual(process.stdout.readline(), 'ready\n')
                    yield process.pid, file, display
                finally:
                    process.stdin.close()

    def replace_file(self, file):
        update = file.with_name('update')
        shutil.copy(file, update)
        update.replace(file)

    def test_running_program_keeps_its_identity_when_its_file_is_replaced_or_removed(self):
        for change in (self.replace_file, Path.unlink):
            with self.subTest(change=change.__name__), self.program('niri') as (pid, file, display):
                before = compositor_peer(display)
                self.assertEqual((before.name, before.pid, program_path(pid)), ('niri', pid, str(file)))
                change(file)
                self.assertEqual(os.readlink(f'/proc/{pid}/exe'), f'{file} (deleted)')
                self.assertEqual(program_path(pid), str(file))
                self.assertEqual(compositor_peer(display), before)

    def test_program_really_named_like_the_mark_keeps_its_own_name(self):
        with self.program('niri (deleted)') as (pid, file, display):
            for change in (lambda _: None, self.replace_file, Path.unlink):
                change(file)
                self.assertEqual(program_path(pid), str(file))
                with self.assertRaisesRegex(AdmissionError, r'Unsupported Wayland peer: niri \(deleted\)$'):
                    compositor_peer(display)

    def test_another_file_named_like_the_mark_does_not_rename_the_program(self):
        with self.program('niri') as (pid, file, display):
            shutil.copy(file, f'{file} (deleted)')
            file.unlink()
            self.assertEqual(program_path(pid), str(file))
            self.assertEqual(compositor_peer(display).pid, pid)

    def test_replaced_program_of_another_name_is_still_refused(self):
        with self.program('weston') as (_, file, display):
            self.replace_file(file)
            with self.assertRaisesRegex(AdmissionError, 'Unsupported Wayland peer: weston$'):
                compositor_peer(display)

    def test_stale_input_method_is_still_recognized_after_its_update(self):
        with self.program('fcitx5') as (pid, file, _):
            self.replace_file(file)
            with (patch('helper_fcitx.current_owner_name', return_value=':1.9'),
                  patch('helper_fcitx.bus_call', side_effect=lambda method, *_: [
                      {'GetConnectionUnixUser': os.getuid(), 'GetConnectionUnixProcessID': pid}[method]])):
                owner = helper_fcitx.current_owner()
        self.assertEqual((owner.pid, owner.executable), (pid, str(file)))
        legacy = replace(owner, cgroup=OwnerTests.legacy.cgroup, wayland='', display='')
        for executable, expected in ((str(file), 'stale'), ('/usr/bin/fcitx5', 'external')):
            self.assertEqual(classify_owner(legacy, replace(RouteTests.niri, start=owner.start + 1), uid=os.getuid(),
                                            executable=executable, competing_display=False), expected)


class AutostartTests(unittest.TestCase):
    def test_managed_hook_asks_about_the_published_profile_not_its_environment(self):
        from types import SimpleNamespace

        for launch in (True, False):
            with self.subTest(launch=launch), tempfile.TemporaryDirectory() as work:
                profile = SimpleNamespace(settings_file=f'{work}/shell/alternate.json',
                                          overrides_dir=f'{work}/shell-config/settings')
                with (patch.dict(os.environ, ATMOSPHERA_SETTINGS_FILE=f'{work}/hook/settings.json'),
                      patch('helper_autostart.route_for', return_value='managed'),
                      patch('helper_autostart.systemd_enrolls_shell', return_value=True),
                      patch('helper_autostart.session_profile', create=True, return_value=profile),
                      patch('helper_autostart.settings_manage_fcitx', return_value=launch) as query):
                    self.assertEqual(suppress_xdg_fcitx(RouteTests.niri), launch)
                self.assertIn(profile, query.call_args.args)

    @patch('helper_autostart.settings_manage_fcitx', return_value=True)
    @patch('helper_autostart.boot_enrolls_shell')
    @patch('helper_autostart.systemd_enrolls_shell')
    @patch('helper_autostart.route_for')
    @patch('helper_autostart.wait_for_boot_profile')
    @patch('helper_autostart.session_profile')
    def test_only_verified_enrolled_managed_niri_skips_distro_start(self, read, wait, route, unit, boot, manage):
        compositor = RouteTests.niri
        route.return_value = 'managed'
        unit.return_value, boot.return_value = True, False
        self.assertFalse(suppress_xdg_fcitx(replace(compositor, name='Hyprland')))
        manage.assert_not_called()
        self.assertTrue(suppress_xdg_fcitx(compositor))
        wait.assert_not_called()
        unit.return_value = False
        self.assertFalse(suppress_xdg_fcitx(compositor))
        boot.return_value = True
        wait.return_value = read.return_value
        self.assertTrue(suppress_xdg_fcitx(compositor))
        wait.assert_called_once_with(Request(compositor, 'managed'))
        for invalid in ('direct', None):
            route.return_value = invalid
            self.assertFalse(suppress_xdg_fcitx(compositor))
        self.assertEqual(manage.call_count, 2)

    def test_boot_config_must_actually_start_the_named_shell(self):
        self.assertTrue(niri_shell_spawn('spawn-at-startup "/usr/bin/qs" "-n" "-c" "atmosphera"\n'))
        for text in ('spawn-at-startup "quickshell" "-c" "atmosphera"',
                     'spawn-at-startup "atmosphera"',
                     'spawn-at-startup "atmosphera" "run"',
                     'spawn-at-startup "/usr/local/bin/atmosphera-launch" "shell"'):
            with self.subTest(text=text):
                self.assertTrue(niri_shell_spawn(text))
        for text in ('// spawn-at-startup "qs" "-c" "atmosphera"',
                     '/-spawn-at-startup "qs" "-c" "atmosphera"',
                     'spawn-at-startup "qs" "-c" "another-shell"',
                     'spawn-at-startup "qs" /-"-c" "atmosphera"',
                     'include "atmosphera.kdl"',
                     'spawn-at-startup "echo" "qs" "-c" "atmosphera"'):
            with self.subTest(text=text):
                self.assertFalse(niri_shell_spawn(text))

    def test_missing_or_replaced_profile_does_not_suppress_the_distro(self):
        peer = RouteTests.niri
        request = Request(peer, 'managed')
        profile = SessionProfile(request, ProfilePaths('/settings.json', '/settings', '/config'), {})
        different_profile = replace(profile, paths=replace(profile.paths, settings_file='/other.json'))
        for results in ([ProfileUnavailable('missing')], [profile, different_profile]):
            with (patch.object(entry, 'display_socket', return_value=Path(peer.socket)),
                  patch.object(entry, 'compositor_peer', return_value=peer),
                  patch('helper_autostart.route_for', return_value='managed'),
                  patch('helper_autostart.systemd_enrolls_shell', return_value=True),
                  patch('helper_autostart.session_profile', side_effect=results),
                  patch('helper_autostart.settings_manage_fcitx', return_value=True)):
                self.assertTrue(entry.allow_xdg_autostart())


class ConflictTests(unittest.TestCase):
    def test_literal_redirections_and_launcher_options(self):
        from helper_fcitx import launches_fcitx, literal_shell_commands

        for script, expected in (
                ('exec /usr/bin/fcitx5 >logs/ime 2>&1', True),
                ('exec /usr/bin/fcitx5 &>>logs/ime', True),
                ('exec /usr/bin/fcitx5 >>$HOME/log', True),
                ('>${HOME}/log exec /usr/bin/fcitx5', True),
                ('echo >>$HOME/fcitx5', False),
                ('>>$HOME/fcitx5', False),
                ('exec $HOME/fcitx5', False),
                ('echo >$(fcitx5)', False),
                ('2>logs/ime env -iu DISPLAY -- /usr/bin/fcitx5', True),
                ('<input command -- env --unset=DISPLAY fcitx5', True),
                ('env -C work --chdir=elsewhere -uDISPLAY fcitx5', True),
                ('echo >fcitx5 3<&0', False),
                ('>fcitx5', False),
                ('echo ">" "fcitx5"', False),
                (r'echo \>fcitx5', False),
                ('env -u DISPLAY echo fcitx5', False),
                ('env --unset fcitx5', False),
                ('command -v fcitx5', False),
                ('cat <<EOF\nfcitx5\nEOF', False)):
            with self.subTest(script=script):
                self.assertEqual(any(launches_fcitx(argv, shell=True) for argv in literal_shell_commands(script)), expected)
        self.assertTrue(launches_fcitx(['env', '-u', 'DISPLAY', '/usr/bin/fcitx5']))
        self.assertFalse(launches_fcitx(['env', '-u', 'DISPLAY', 'echo', '/usr/bin/fcitx5']))

    def test_parse_effective_tree_and_preserve_user_files(self):
        with tempfile.TemporaryDirectory() as work:
            directory = Path(work)
            base = directory / 'custom.kdl'
            nested = directory / 'nested.kdl'
            generated = directory / 'atmosphera-input.kdl'
            base.write_text('include "nested.kdl"\ninclude "atmosphera-input.kdl"\n')
            nested.write_text('// spawn-at-startup "fcitx5"\n/-spawn-at-startup "fcitx5"\n'
                              'spawn-at-startup "env" "A=B" "/usr/bin/fcitx5" "--replace"\n')
            generated.write_text('// Generated by Atmosphera from Settings \u2192 Shortcuts. Do not edit.\n'
                                 'spawn-at-startup "fcitx5"\n')
            self.assertEqual(startup_conflicts(base, directory), [(nested, 3)])
            self.assertIn('"--replace"', nested.read_text())
            self.assertNotIn('spawn-at-startup', generated.read_text())
            generated.write_text('// User file, despite its basename\nspawn-at-startup "fcitx5"\n')
            self.assertEqual(startup_conflicts(base, directory), [(nested, 3), (generated, 2)])
            self.assertIn('spawn-at-startup', generated.read_text())

    def test_input_layer_written_during_the_scan_is_read_again(self):
        header = '// Generated by Atmosphera from Settings \u2192 Shortcuts. Do not edit.\n'
        scan = helper_fcitx.niri_config.scan_includes
        for writes in (1, 1000):
            with self.subTest(writes=writes), tempfile.TemporaryDirectory() as work:
                directory = Path(work)
                base, generated = directory / 'config.kdl', directory / 'atmosphera-input.kdl'
                base.write_text(f'include "{generated.name}"\n')
                generated.write_text(header + 'spawn-at-startup "fcitx5"\n')
                scans = []

                def scan_then_write(*args):
                    scan(*args)
                    scans.append(args)
                    if len(scans) <= writes:
                        generated.write_text(f'{header}spawn-at-startup "fcitx5"\n// {len(scans)}\n')

                with patch.object(helper_fcitx.niri_config, 'scan_includes', scan_then_write):
                    if writes == 1:
                        self.assertEqual(startup_conflicts(base, directory), [])
                        self.assertEqual(generated.read_text(), header + '// 1\n')
                    else:
                        with self.assertRaisesRegex(helper_fcitx.niri_config.ConfigError, 'changed during migration'):
                            startup_conflicts(base, directory)
                        self.assertEqual(generated.read_text().splitlines()[-1], f'// {len(scans)}')

    def test_parse_commands_not_arguments(self):
        with tempfile.TemporaryDirectory() as work:
            directory = Path(work)
            config = directory / 'config.kdl'
            config.write_text('spawn-at-startup "notify-send" "fcitx5"\n'
                              'spawn-sh-at-startup "notify-send fcitx5"\n'
                              'spawn-at-startup "sh" "-c" "echo fcitx5"\n'
                              'spawn-at-startup "env" "A=B" "/usr/bin/fcitx5" "-d"\n'
                              'spawn-at-startup "sh" "-c" "exec /usr/bin/fcitx5"\n'
                              'spawn-sh-at-startup "echo ready; env A=B fcitx5"\n'
                              'spawn-sh-at-startup "notify-send \\"use ; fcitx5\\""\n'
                              'spawn-sh-at-startup "notify-send \';\' fcitx5"\n'
                              'spawn-at-startup "env" "echo" "/usr/bin/fcitx5"\n'
                              'spawn-at-startup "sh" "-c" "echo ready" "fcitx5"\n')
            self.assertEqual(startup_conflicts(config, directory), [(config, 4), (config, 5), (config, 6)])


class PreferenceTests(unittest.TestCase):
    def test_supervised_start_does_not_replace_an_elected_shell_profile(self):
        with (patch.object(sys, 'argv', ['session-helpers.py', 'publish-profile']),
              patch.object(entry, 'serialize_requests'),
              patch.object(entry, 'resolve_settings_paths', return_value={'stub': 'paths'}),
              patch.object(entry, 'bus_call', return_value=[True]) as bus,
              patch.object(entry, 'request_admission') as admit):
            self.assertEqual(entry.main(), 0)
        admit.assert_not_called()
        bus.assert_called_once_with('NameHasOwner', 's', 'app.atmosphera.Shell')

    @patch.object(entry, 'serialize_requests')
    @patch.object(entry, 'request_admission')
    @patch.object(entry, 'withdraw_fcitx')
    def test_turning_off_withdraws_without_admitting_a_graphical_session(self, withdraw, admit, serialize):
        @contextmanager
        def serialized():
            yield

        serialize.side_effect = serialized
        with patch.object(sys, 'argv', ['session-helpers.py', 'fcitx-off']), redirect_stderr(StringIO()) as stderr:
            self.assertEqual(entry.main(), 0, stderr.getvalue())
        admit.assert_called_once_with(None, start=False)
        withdraw.assert_called_once_with()
        admit.side_effect = AdmissionError('graphical target deactivating')
        for action in ('admit', 'fcitx-on'):
            with self.subTest(action=action), patch.object(sys, 'argv', ['session-helpers.py', action]), redirect_stderr(StringIO()):
                admit.reset_mock()
                self.assertEqual(entry.main(), 1)
                admit.assert_called_once_with(None, start=True)
        withdraw.assert_called_once_with()


class HarnessTests(unittest.TestCase):
    def test_niri_ab_backup_accepts_exact_shipped_bytes_not_user_edits(self):
        from types import SimpleNamespace

        root = Path(__file__).resolve().parents[2]
        namespace = runpy.run_path(str(root / 'Scripts/dev/inputmethod-regression.py'))
        backup_niri = namespace['backup_niri']
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            niri = work / 'niri'
            niri.mkdir()
            installed = niri / 'atmosphera-i18n.kdl'
            shipped = (root / 'Configs/niri' / installed.name).read_bytes()
            installed.write_bytes(shipped)
            context = SimpleNamespace(source=root, work=work, profile='A')
            with patch.dict(backup_niri.__globals__, NIRI_DIR=niri):
                backup_niri(context)
                self.assertEqual((context.niri_backup / installed.name).read_bytes(), shipped)
                installed.write_bytes(shipped + b'// user edit\n')
                context.work = work / 'other'
                context.profile = 'B'
                with self.assertRaisesRegex(namespace['SetupError'], 'not the shipped file'):
                    backup_niri(context)
                self.assertFalse(context.work.exists())

    def test_tty_defer_requires_admit_flag_and_missing_display_together(self):
        for action, flag, error, status in (
                ('admit', True, DisplayUnavailable('no display'), 3),
                ('admit', False, DisplayUnavailable('no display'), 1),
                ('admit', True, AdmissionError('wrong generation'), 1),
                ('fcitx-on', True, DisplayUnavailable('no display'), 1)):
            argv = ['session-helpers.py', action] + (['--defer-no-display'] if flag else [])
            with (self.subTest(argv=argv, error=error), patch.object(sys, 'argv', argv),
                  patch.object(entry, 'serialize_requests'),
                  patch.object(entry, 'request_admission', side_effect=error), redirect_stderr(StringIO())):
                self.assertEqual(entry.main(), status)


if __name__ == '__main__':
    unittest.main()
