#!/usr/bin/env python3
"""Exercise the native and refusing wallpaper facades in an owned Wayland guest."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from xml.sax.saxutils import escape

from fixture_profile import without_shell_overrides
from guest_profile import activate_profile, profile_argument
from image_decoding_fixtures import colored_png


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    profile_argument(parser)
    parser.add_argument('--source', required=True, type=Path, help='Shell tree to exercise (may be the base revision)')
    parser.add_argument('--output', required=True, type=Path, help='Fresh directory under the profile journal root')
    args = parser.parse_args()
    profile = activate_profile(args.guest_profile)
    source, output = args.source.absolute(), args.output.absolute()
    if (source != source.resolve() or not source.is_relative_to(profile.workspace)
            or not (source / 'shell.qml').is_file()):
        parser.error('source must be a canonical shell tree in the owned workspace')
    if (output != output.resolve() or not output.is_relative_to(profile.journal_base)
            or output == profile.journal_base or output.exists()):
        parser.error('output must be a fresh canonical child of the profile journal root')
    profile.prepare_roots()
    output.mkdir(mode=0o700)
    fixture = Path(__file__).with_name('fixtures') / 'plugin-wallpaper-api.qml'
    events = fixture.with_name('wallpaper-api-events.js')
    (output / 'fixture.sha256').write_text(hashlib.sha256(fixture.read_bytes()).hexdigest() + '\n')
    (output / 'events.sha256').write_text(hashlib.sha256(events.read_bytes()).hexdigest() + '\n')
    picture = output / 'picture.png'
    picture.write_bytes(colored_png((68, 119, 160, 255), width=64, height=32))

    env = without_shell_overrides() | profile.session_environment()
    env.pop('DBUS_SESSION_BUS_ADDRESS', None)
    env.update(WAYLAND_DISPLAY=str(profile.session_runtime / profile.wayland_display),
               XDG_CURRENT_DESKTOP='niri', QT_QPA_PLATFORM='wayland', LC_ALL='C.UTF-8',
               QML_DISABLE_DISK_CACHE='1', MW_WALLPAPER_TEST_PICTURE=str(picture))
    for mode in ('unlinked', 'linked'):
        lane = output / mode
        lane.mkdir()
        result = run_mode(profile, source, lane, env.copy(), fixture, mode == 'linked')
        if result:
            return result
    return 0


def run_mode(profile, source, output, env, fixture, linked):
    env['MW_WALLPAPER_TEST_LINKED'] = '1' if linked else '0'
    for part in ('config', 'cache', 'data', 'state'):
        directory = output / part
        directory.mkdir(mode=0o700)
        env[f'XDG_{part.upper()}_HOME'] = str(directory)
        if part != 'data':
            env[f'ATMOSPHERA_{part.upper()}_DIR'] = str(directory) + '/'
    settings = output / 'config/settings'
    settings.mkdir()
    (settings / 'wallpaper.json').write_text(json.dumps({'linkLightAndDarkWallpapers': linked}) + '\n')

    with tempfile.TemporaryDirectory(prefix='wall-', dir=profile.work_base) as work, \
         tempfile.TemporaryDirectory(prefix='wa-', dir=profile.runtime_base) as runtime:
        shell = Path(work) / 'shell'
        shutil.copytree(source, shell, symlinks=True, ignore=shutil.ignore_patterns('.git', '.envrc', '__pycache__'))
        entry = shell / 'wallpaper-api-fixture.qml'
        shutil.copyfile(fixture, entry)
        shutil.copyfile(fixture.with_name('wallpaper-api-events.js'), entry.with_name('wallpaper-api-events.js'))
        bus_config = output / 'bus.conf'
        bus_config.write_text(f'''<busconfig>
  <type>session</type>
  <listen>unix:path={escape(runtime)}/dbus</listen>
  <auth>EXTERNAL</auth>
  <policy context="default">
    <allow send_destination="*"/>
    <allow receive_sender="*"/>
    <allow own="*"/>
  </policy>
</busconfig>
''')
        env['XDG_RUNTIME_DIR'] = runtime
        for phase in ('restore', 'restart'):
            result = run_phase(output, work, env, bus_config, entry, phase)
            if result:
                return result
    return 0


def run_phase(output, work, env, bus_config, entry, phase):
    log_path = output / f'{phase}.log'
    env['MW_WALLPAPER_TEST_RESTART'] = '1' if phase == 'restart' else '0'
    with log_path.open('w') as log:
        result = subprocess.run(['unshare', '--user', '--map-current-user', '--pid', '--fork', '--mount-proc',
                                 '--kill-child', '--forward-signals', 'timeout', '--kill-after=5s', '45s',
                                 'dbus-run-session', '--config-file=' + str(bus_config), '--',
                                 'qs', '-n', '-p', str(entry), '--no-color'],
                                cwd=work, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=60)

    (output / f'{phase}.exit-code').write_text(f'{result.returncode}\n')
    log = log_path.read_text()
    print(log, end='')
    if re.search(r'ReferenceError|TypeError|SyntaxError|Cannot assign|Unable to assign|Binding loop|Failed to load configuration', log):
        return 1
    if result.returncode == 2 and 'MW_WALLPAPER_API: RED native wallpaper facade missing' in log:
        return 2
    if result.returncode == 0 and log.count('MW_WALLPAPER_API: PASS ') == 1:
        return 0
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
