#!/usr/bin/env python3
"""Cold upgrade from a v0.14.0 tree, using private profiles in the assigned VM."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from xml.sax.saxutils import escape

from guest_profile import activate_profile, profile_argument
from qml_probe import inject_probe, probe_owner_path


PROBE = '''
  IpcHandler {
    target: "sourceProof"
    function ready(): string { return String(Settings.isLoaded && ShellRegistration.ipcReady && (Registry.initialProfileReady ?? true)) }
    function stop() { Qt.callLater(Qt.quit) }
'''

CANDIDATE_PROBE = '''
    function panel() { return PanelService.getPanel("wallpaperPanel", Quickshell.screens[0]) }
    function selection(): string {
      return JSON.stringify({
        key: Settings.data.wallpaper.source, active: panel()?.contentItem?.pluginSource?.name ?? "",
        menu: WallpaperSources.entries.map(source => source.name).sort(),
        useWallhaven: Settings.data.wallpaper.useWallhaven, monitorPools: Settings.data.wallpaper.monitorPools
      });
    }
    function select(name: string) {
      const row = WallpaperSources.menu.find(source => source.name === name);
      if (row)
        panel()?.contentItem?.selectSource(row.key);
    }
    function disable(key: string): bool { return Service.disablePlugin(key) }
    function pid(): int { return Quickshell.processId }
    function prepareCapture(): bool {
      const key = Registry.generateCompositeKey("atmosphera-icons", Registry.builtinSourceUrl);
      if (!IconRegistry.iconSets[key])
        return false;
      ToastService.dismissToast();
      return true;
    }
    function browserInfo(): string {
      function listing(item) {
        if (item?.focusViewportByDefault && item.request?.browser)
          return item;
        for (const child of item?.children ?? []) {
          const found = listing(child);
          if (found)
            return found;
        }
        return null;
      }
      const view = listing(panel()?.contentItem);
      const browser = view?.request.browser;
      function search(item) {
        if (item?.visible && item.inputItem && item.placeholderText === I18n.tr("placeholders.search-wallpapers"))
          return item;
        for (const child of item?.children ?? []) {
          const found = search(child);
          if (found)
            return found;
        }
        return null;
      }
      const input = search(panel()?.contentItem);
      const rows = [];
      const count = browser?.status === "ready" ? browser.count : 0;
      // Keep the IPC reply bounded even when a directory contains many files.
      for (let index = 0; index < Math.min(count, 8); ++index)
        rows.push(browser.entry(index).path);
      return JSON.stringify({path: browser?.currentPath ?? "", focus: view?.navigationFocused ?? false,
                             rows, count, hidden: browser?.showHidden ?? false, mode: view?.request.viewMode ?? "",
                             query: browser?.filterText ?? "", headerText: input?.text ?? "",
                             headerFocus: input?.inputItem?.activeFocus ?? false});
    }
'''


def wait_for(label, read, matches=bool):
    deadline = time.monotonic() + 40
    value = None
    while time.monotonic() < deadline:
        try:
            value = read()
            if matches(value):
                return value
        except (FileNotFoundError, json.JSONDecodeError, subprocess.TimeoutExpired):
            pass
        time.sleep(.12)
    raise AssertionError((label, value))


def stage(tree, destination, candidate):
    shutil.copytree(tree, destination, ignore=shutil.ignore_patterns('.git', '.a-tmp', '.envrc'))
    owner = probe_owner_path(destination)
    text = owner.read_text().replace('import Quickshell\n', 'import Quickshell\nimport Quickshell.Io\n', 1)
    owner.write_text(inject_probe(text, PROBE + (CANDIDATE_PROBE if candidate else '') + '}'))


def verify_case(root, args, guest, runtime, case, legacy):
    root.mkdir()
    config, cache, state, pictures = [root / name for name in ('config', 'cache', 'state', 'pictures')]
    for directory in (config, cache, state, pictures):
        directory.mkdir()
    shell = root / 'shell'
    settings = config / 'settings.json'
    sources = args.release / 'builtin/plugins/atmosphera-wallpapers'
    first = pictures / 'A #%.png'
    shutil.copyfile(sources / 'abstract-dark.png', first)
    sub = pictures / 'Browse'
    sub.mkdir()
    second = sub / 'B.jpg'
    shutil.copyfile(sources / 'big-sur-6.jpg', second)
    bulk = sub / 'Many pictures'
    if case == 'default' and args.hardware:
        bulk.mkdir()
        for index in range(1000):
            (bulk / f'{index:04}.png').hardlink_to(first)
    (pictures / 'Not a picture.txt').write_text('not an image')
    (pictures / '.Hidden.png').hardlink_to(first)
    settings.write_text(json.dumps(dict(settingsVersion=65, wallpaper=dict(legacy, directory=str(pictures)),
        general=dict(showChangelogOnStartup=False, animationDisabled=True), plugins=dict(notifyUpdates=False),
        inputMethod=dict(launchFcitx5=False), colorSchemes=dict(useWallpaperColors=False))))
    (config / 'colors.json').write_text(json.dumps(json.loads((args.release / 'Assets/ColorScheme/MacOS/MacOS.json').read_text())['dark']))
    bus_config = root / 'bus.conf'
    bus_config.write_text(f'<busconfig><type>session</type><auth>EXTERNAL</auth>'
        f'<listen>unix:path={escape(str(runtime / "bus"))}</listen><policy context="default">'
        '<allow send_destination="*"/><allow receive_sender="*"/><allow own="*"/></policy></busconfig>')
    base = guest.session_environment()
    env = dict(os.environ, **base)
    env.update(WAYLAND_DISPLAY=str(guest.session_runtime / guest.wayland_display), XDG_RUNTIME_DIR=str(runtime),
               DBUS_SESSION_BUS_ADDRESS='unix:path=' + str(runtime / 'bus'),
               ATMOSPHERA_CONFIG_DIR=str(config) + '/', ATMOSPHERA_CACHE_DIR=str(cache) + '/',
               ATMOSPHERA_STATE_DIR=str(state) + '/', ATMOSPHERA_SETTINGS_FILE=str(settings),
               ATMOSPHERA_UPGRADELOG_URL='http://127.0.0.1:9', LANG='en_US.UTF-8')
    command = ['qs', '-p', str(shell / 'shell.qml')]

    def ipc(*tokens):
        result = subprocess.run([*command, 'ipc', 'call', *map(str, tokens)], env=env,
                                capture_output=True, text=True, timeout=5)
        return result.stdout.strip() if result.returncode == 0 else ''

    def boot(label, check):
        with (root / (label + '.log')).open('w') as log:
            process = subprocess.Popen(['dbus-run-session', '--config-file=' + str(bus_config), '--',
                                        *command, '-n', '--no-color'], env=env, stdout=log, stderr=subprocess.STDOUT)
            try:
                wait_for(label + ' ready', lambda: ipc('sourceProof', 'ready') == 'true')
                return check()
            finally:
                ipc('sourceProof', 'stop')
                assert process.wait(50) == 0, label

    def released():
        registry = json.loads((config / 'plugins.json').read_text())
        assert registry['version'] == 6
        assert any(row['url'] == 'https://github.com/atmosphera/atmosphera-wallpapers' for row in registry['sources'])
        ipc('wallpaper', 'set', first, 'all')
        wait_for('published runtime wallpaper', lambda: ipc('wallpaper', 'get', 'all') == str(first))
        wait_for('published persisted wallpaper', lambda: str(first) in (cache / 'wallpapers.json').read_text())

    stage(args.release, shell, False)
    boot('published', released)
    saved_settings = settings.read_bytes()
    saved_wallpaper = first.read_bytes()
    shell.rename(root / 'published-tree')
    stage(args.source, shell, True)
    source_hash = hashlib.sha256(f'file://{shell}/builtin/plugins'.encode()).hexdigest()[:6]
    local, builtin = (f'{source_hash}:{name}' for name in ('local-disk', 'builtin-wallpapers'))

    def selection():
        return json.loads(ipc('sourceProof', 'selection'))

    def opened(name):
        ipc('wallpaper', 'toggle')
        return wait_for('open with ' + name, selection, lambda row: row['active'] == name)

    def upgraded():
        row = opened('Local Disk')
        assert row == dict(key=local, active='Local Disk', menu=['Built-in', 'Local Disk'],
                           useWallhaven=legacy.get('useWallhaven', False), monitorPools=legacy.get('monitorPools', [])), row
        assert settings.read_bytes() == saved_settings
        assert ipc('wallpaper', 'get', 'all') == str(first) and first.read_bytes() == saved_wallpaper
        assert str(first) in (cache / 'wallpapers.json').read_text()
        if case != 'default':
            return
        browser = wait_for('embedded image-only browser', lambda: json.loads(ipc('sourceProof', 'browserInfo')),
                           lambda row: row['count'] == 2 and set(row['rows']) == {str(first), str(sub)})
        assert browser['path'] == str(pictures) and not browser['hidden']
        if args.hardware:
            drive_browser(ipc, env, root, first, second, bulk)
        ipc('sourceProof', 'select', 'Built-in')
        wait_for('Built-in selected', lambda: selection()['active'] == 'Built-in')
        shard = config / 'settings' / 'wallpaper.json'
        wait_for('selected plugin is persisted', lambda: json.loads(shard.read_text()).get('source') == builtin)

    def restarted():
        assert opened('Built-in')['key'] == builtin
        assert ipc('sourceProof', 'disable', builtin) == 'true'
        fallback = wait_for('disabled plugin falls back to Local Disk', selection, lambda row: row['active'] == 'Local Disk')
        assert fallback['key'] == builtin and fallback['menu'] == ['Local Disk']
        assert ipc('wallpaper', 'get', 'all') == str(second if args.hardware else first)

    boot('upgraded', upgraded)
    if case == 'default':
        boot('restarted', restarted)
    print(f'PASS: v0.14.0 {case} -> {local}, applied image and legacy settings preserved', flush=True)


def drive_browser(ipc, env, root, first, second, bulk):
    def browser():
        return json.loads(ipc('sourceProof', 'browserInfo'))

    def key(*codes):
        print('KEY ' + ','.join(codes), flush=True)
        assert input() == 'INJECTED'

    wait_for('listing focus', lambda: browser()['focus'])
    wait_for('toolbar icons registered', lambda: ipc('sourceProof', 'prepareCapture') == 'true')
    subprocess.run(['grim', str(root / 'local-disk.png')], env=env, check=True, timeout=10)
    key('ctrl', 'f')
    wait_for('Ctrl+F focuses wallpaper header', browser, lambda row: row['headerFocus'])
    key('a')
    wait_for('header query filters names', browser, lambda row: row['rows'] == [str(first)])
    key('backspace')
    wait_for('clearing query restores folder', lambda: len(browser()['rows']) == 2)
    key('down')
    wait_for('Down focuses the file listing', lambda: browser()['focus'])
    key('home')
    key('ret')
    wait_for('Enter navigates into Browse', browser,
             lambda row: row['path'] == str(second.parent) and row['rows'] == [str(bulk), str(second)])
    key('end')
    key('ret')
    wait_for('Enter applies current file', lambda: ipc('wallpaper', 'get', 'all') == str(second))
    proc = Path('/proc') / ipc('sourceProof', 'pid')
    key('home')
    key('ret')
    wait_for('opens the 1,000-picture folder', browser,
             lambda row: row['path'] == str(bulk) and row['count'] == 1000)
    soft_limit = int(next(line for line in (proc / 'limits').read_text().splitlines()
                          if line.startswith('Max open files')).split()[3])
    descriptors = len(list((proc / 'fd').iterdir()))
    assert soft_limit == 1024 and descriptors < soft_limit // 2, (soft_limit, descriptors)
    print(f'PASS: 1,000 pictures, {descriptors}/{soft_limit} open descriptors', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    profile_argument(parser)
    for name in ('source', 'release', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--hardware', action='store_true', help='exchange KEY/INJECTED with the VM input driver')
    args = parser.parse_args()
    guest = activate_profile(args.guest_profile)
    assert all(path.resolve().is_relative_to(guest.workspace) for path in (args.source, args.release, args.output))
    assert (args.release / 'VERSION').read_text().strip() == '0.14.0'
    guest.prepare_roots()
    args.output.mkdir()
    for case, values in [('default', {}), ('wallhaven', {'useWallhaven': True, 'wallhavenQuery': 'sea'}),
                         ('pool', {'monitorPools': [{'name': 'Virtual-1', 'pools': [{'id': 'old-pack', 'active': True, 'rotate': False}]}]})]:
        with tempfile.TemporaryDirectory(prefix='a', dir=guest.runtime_base) as runtime:
            verify_case(args.output / case, args, guest, Path(runtime), case, values)


if __name__ == '__main__':
    main()
