#!/usr/bin/env python3
"""Cold upgrade from a v0.14.0 tree, using private profiles in the assigned VM."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from xml.sax.saxutils import escape

from fixture_profile import without_shell_overrides
from guest_profile import activate_profile, profile_argument
from presentation_harness import DEFAULT_BUDGET, run_harness
from qml_probe import inject_probe, probe_owner_path


PROBE = '''
  IpcHandler {
    target: "sourceProof"
    function ready(): string { return String(Settings.isLoaded && ShellRegistration.ipcReady && (Registry.initialProfileReady ?? true)) }
    function stop() { Qt.callLater(Qt.quit) }
'''

DESCRIPTOR_PROBE = '''
import json
import os
from pathlib import Path
import resource
import sys

def sample_parent(expected_pid):
    pid = os.getppid()
    if pid != expected_pid:
        raise RuntimeError(f"Sampler parent {pid} is not the requesting shell {expected_pid}")
    proc = Path('/proc') / str(pid)
    namespace = (proc / 'ns/pid').readlink()
    if namespace != Path('/proc/self/ns/pid').readlink():
        raise RuntimeError("Sampler and its requesting shell must share the PID namespace")
    return dict(pid=pid, namespace=str(namespace), limit=resource.prlimit(pid, resource.RLIMIT_NOFILE)[0],
                count=sum(1 for _ in (proc / 'fd').iterdir()))

print(json.dumps(sample_parent(int(sys.argv[1]))))
'''

CANDIDATE_PROBE = '''
    function panel() { return PanelService.getPanel("wallpaperPanel", Quickshell.screens[0]) }
    function sourceMenu(item) {
      if (item?.showIcons && Array.isArray(item.model) && item.model.some(row => row.key === WallpaperSources.activeSource?.key))
        return item;
      for (const child of item?.children ?? []) {
        const found = sourceMenu(child);
        if (found)
          return found;
      }
      return null;
    }
    function selection(): string {
      const contents = panel()?.contentItem;
      return JSON.stringify({
        key: Settings.data.wallpaper.source, active: contents?.pluginSource?.name ?? "",
        menu: (sourceMenu(contents)?.model ?? []).map(source => source.name).sort(),
        useWallhaven: Settings.data.wallpaper.useWallhaven, monitorPools: Settings.data.wallpaper.monitorPools,
        wallhavenQuery: Settings.data.wallpaper.wallhavenQuery
      });
    }
    function select(name: string) {
      const row = sourceMenu(panel()?.contentItem)?.model.find(source => source.name === name);
      if (row)
        panel()?.contentItem?.selectSource(row.key);
    }
    function disable(key: string): bool { return Service.disablePlugin(key) }
    function focusBrowser() { panel()?.contentItem?.focusSource() }
    function favoriteControls(): string {
      const rows = [];
      function collect(item) {
        if (item?.visible && item.objectName === "wallpaperFavoriteButton") {
          const control = item.parent;
          const position = item.mapToGlobal(item.width / 2, item.height / 2);
          rows.push({path: control.path, favorite: control.favorite, x: position.x, y: position.y});
        }
        for (const child of item?.children ?? [])
          collect(child);
      }
      collect(panel()?.contentItem);
      return JSON.stringify(rows);
    }
    property Process descriptorSampler: Process {
      property string report: ""
      command: ["python3", "-B", "-c", DESCRIPTOR_PROBE_SCRIPT, String(Quickshell.processId)]
      stdout: StdioCollector { id: descriptorOutput }
      stderr: StdioCollector { id: descriptorErrors }
      onExited: (code, status) => report = code === 0 && status === 0 ? descriptorOutput.text.trim()
                         : JSON.stringify({error: descriptorErrors.text.trim(), code, status})
    }
    function sampleDescriptors(): bool {
      if (descriptorSampler.running)
        return false;
      descriptorSampler.report = "";
      descriptorSampler.running = true;
      return true;
    }
    function descriptorReport(): string { return descriptorSampler.report }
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
                             cursor: view?.request.selection.cursor ?? -1,
                             keybinds: Settings.data.general.keybinds,
                             hasNavigationRoute: typeof view?.navigationApi?.navigationCommand === 'function',
                             rows, count, hidden: browser?.showHidden ?? false, mode: view?.request.viewMode ?? "",
                             query: browser?.filterText ?? "", headerText: input?.text ?? "",
                             headerFocus: input?.inputItem?.activeFocus ?? false});
    }
'''.replace('DESCRIPTOR_PROBE_SCRIPT', json.dumps(DESCRIPTOR_PROBE))

RELEASE_PROBE = '''
    function enableWallhaven(): bool {
      Settings.data.wallpaper.useWallhaven = true;
      return true;
    }
'''
WRONG_SOURCE = 'https://github.com/atmosphera/atmosphera-wallpapers'
OTHER_SOURCE = {'name': 'User wallpapers', 'enabled': False, 'url': 'https://github.com/atmosphera-dev/atmosphera-wallpapers'}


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
    owner.write_text(inject_probe(text, PROBE + (CANDIDATE_PROBE if candidate else RELEASE_PROBE) + '}'))


def wait_for_saved_wallpaper(cache, expected):
    def saved_paths():
        rows = json.loads((cache / 'wallpapers.json').read_text())['wallpapers']
        return {path for entry in rows.values() for path in (entry.values() if isinstance(entry, dict) else [entry])}

    wait_for('final wallpaper written before restart', saved_paths, lambda paths: expected in paths)


def owned_shell_worker(abort, argv):
    """Exit on abort; the harness PID namespace owns every descendant."""
    if os.readlink('/proc/self/ns/pid') == os.environ['PRESENTATION_HARNESS_PARENT_NAMESPACE']:
        raise RuntimeError('upgrade shell must run in its private PID namespace')
    process = subprocess.Popen(argv, stdin=subprocess.DEVNULL)
    while not abort.exists():
        try:
            return process.wait(timeout=0.1)
        except subprocess.TimeoutExpired:
            pass
    return 1


def stop_owned_shell(future, abort, stop, timeout):
    try:
        stop()
        try:
            execution = future.result(timeout=timeout)
        except TimeoutError as error:
            raise RuntimeError('shell did not exit after graceful stop') from error
        if execution['exit_code'] != 0 or execution['timed_out'] or not execution['cleanup_complete']:
            raise RuntimeError(f'upgrade shell teardown failed: {execution}')
    except BaseException as error:
        try:
            abort.touch()
            execution = future.result()  # The project harness still enforces its own deadline.
            if not execution['cleanup_complete']:
                error.add_note(f'Namespace cleanup incomplete: {execution}')
        except Exception as cleanup_error:
            error.add_note(f'Namespace cleanup failed: {cleanup_error!r}')
        raise


def boot_shell(work, argv, env, check, stop, stop_timeout=50):
    work.mkdir(mode=0o700)
    abort = work / 'abort'
    work.with_suffix('.log').symlink_to(Path(work.name) / 'shell.log')
    command = [sys.executable, '-B', Path(__file__).resolve(), '--shell-worker', abort, *argv]
    # The outer driver keeps its stdin/stdout for the KEY/CLICK handshake.
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(run_harness, command, work, env, DEFAULT_BUDGET)
        try:
            result = check()
        except BaseException as error:
            try:
                stop_owned_shell(future, abort, stop, stop_timeout)
            except BaseException as stop_error:
                error.add_note(f'Teardown: {stop_error!r}; see {work / "execution.json"}')
            raise
        stop_owned_shell(future, abort, stop, stop_timeout)
        return result


def verify_case(root, args, guest, runtime, case, legacy):
    root.mkdir()
    config, cache, state, pictures = [root / name for name in ('config', 'cache', 'state', 'pictures')]
    for directory in (config, cache, state, pictures):
        directory.mkdir()
    shell = root / 'shell'
    settings = config / 'settings.json'
    shard = config / 'settings' / 'wallpaper.json'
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
        general=dict(showChangelogOnStartup=False, animationDisabled=True, **(dict(keybinds={
            'keyDown': ['J'], 'keyRight': ['L'], 'keyEnter': ['K', 'Backspace', 'Ctrl+A']}) if args.configured_keys else {})), plugins=dict(notifyUpdates=False),
        inputMethod=dict(launchFcitx5=False), colorSchemes=dict(useWallpaperColors=False))))
    if case in ('wallhaven', 'pool'):
        shard.parent.mkdir()
        shard_values = dict(legacy, wallhavenQuery='sea', privateKey={'label': 'preserve me'})
        if case == 'wallhaven':
            shard_values['useWallhaven'] = False
        shard.write_text(json.dumps(shard_values))
    (config / 'colors.json').write_text(json.dumps(json.loads((args.release / 'Assets/ColorScheme/MacOS/MacOS.json').read_text())['dark']))
    bus_config = root / 'bus.conf'
    bus_config.write_text(f'<busconfig><type>session</type><auth>EXTERNAL</auth>'
        f'<listen>unix:path={escape(str(runtime / "bus"))}</listen><policy context="default">'
        '<allow send_destination="*"/><allow receive_sender="*"/><allow own="*"/></policy></busconfig>')
    base = guest.session_environment()
    env = dict(without_shell_overrides(), **base)
    env.update(WAYLAND_DISPLAY=str(guest.session_runtime / guest.wayland_display), XDG_RUNTIME_DIR=str(runtime),
               DBUS_SESSION_BUS_ADDRESS='unix:path=' + str(runtime / 'bus'),
               ATMOSPHERA_CONFIG_DIR=str(config) + '/', ATMOSPHERA_CACHE_DIR=str(cache) + '/',
               ATMOSPHERA_STATE_DIR=str(state) + '/', ATMOSPHERA_SETTINGS_FILE=str(settings),
               ATMOSPHERA_UPGRADELOG_URL='http://127.0.0.1:9', LANG='en_US.UTF-8')
    command = ['qs', '-p', str(shell / 'shell.qml')]

    def ipc(*tokens, required=False):
        result = subprocess.run([*command, 'ipc', 'call', *map(str, tokens)], env=env,
                                capture_output=True, text=True, timeout=5, check=required)
        return result.stdout.strip() if result.returncode == 0 else ''

    def boot(label, check):
        def ready_check():
            wait_for(label + ' ready', lambda: ipc('sourceProof', 'ready') == 'true')
            return check()

        return boot_shell(root / label, ['dbus-run-session', '--config-file=' + str(bus_config), '--',
                                        *command, '-n', '--no-color'], env, ready_check,
                          lambda: ipc('sourceProof', 'stop', required=True))

    def released():
        registry = json.loads((config / 'plugins.json').read_text())
        assert registry['version'] == 6
        assert any(row['url'] == WRONG_SOURCE for row in registry['sources'])
        if case == 'wallhaven':
            assert ipc('sourceProof', 'enableWallhaven') == 'true'
            wait_for('v0.14.0 Wallhaven preference save', lambda: json.loads(shard.read_text()).get('useWallhaven') is True)
        ipc('wallpaper', 'set', first, 'all')
        wait_for('published runtime wallpaper', lambda: ipc('wallpaper', 'get', 'all') == str(first))
        wait_for('published persisted wallpaper', lambda: str(first) in (cache / 'wallpapers.json').read_text())

    stage(args.release, shell, False)
    boot('published', released)
    saved_settings = settings.read_bytes()
    saved_shard = shard.read_bytes() if shard.exists() else None
    saved_wallpaper = first.read_bytes()
    registry_path = config / 'plugins.json'
    registry = json.loads(registry_path.read_text())
    registry['sources'].append(OTHER_SOURCE)
    expected_sources = [row for row in registry['sources'] if row['url'] != WRONG_SOURCE]
    registry_path.write_text(json.dumps(registry))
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
                           wallhavenQuery='sea' if saved_shard is not None else ''), row
        assert settings.read_bytes() == saved_settings
        if saved_shard is not None:
            assert shard.read_bytes() == saved_shard
        wait_for('retired source removed from plugins.json',
                 lambda: json.loads(registry_path.read_text())['sources'], lambda rows: rows == expected_sources)
        assert ipc('wallpaper', 'get', 'all') == str(first) and first.read_bytes() == saved_wallpaper
        assert str(first) in (cache / 'wallpapers.json').read_text()
        if case != 'default':
            return
        browser = wait_for('embedded image-only browser', lambda: json.loads(ipc('sourceProof', 'browserInfo')),
                           lambda row: row['count'] == 2 and set(row['rows']) == {str(first), str(sub)})
        assert browser['path'] == str(pictures) and not browser['hidden']
        if args.hardware:
            drive_browser(ipc, env, root, first, second, bulk)
        if args.configured_keys:
            drive_configured_local_keys(ipc, second)
        if args.favorites:
            ipc('wallpaper', 'set', second, 'all')
            wait_for('another wallpaper before starring', lambda: ipc('wallpaper', 'get', 'all') == str(second))
            exercise_favorite(ipc, env, root, 'local', first, browser_before=[str(sub), str(first)])
        ipc('sourceProof', 'select', 'Built-in')
        wait_for('Built-in selected', lambda: selection()['active'] == 'Built-in')
        if args.configured_keys:
            drive_configured_builtin_keys(ipc)
        if args.favorites:
            controls = wait_for('both Built-in controls', lambda: json.loads(ipc('sourceProof', 'favoriteControls')),
                                lambda rows: len(rows) == 2)
            chosen = next(Path(row['path']) for row in controls if Path(row['path']).name == 'big-sur-6.jpg')
            exercise_favorite(ipc, env, root, 'builtin', chosen)
        wait_for('selected plugin is persisted', lambda: json.loads(shard.read_text()).get('source') == builtin)
        wait_for_saved_wallpaper(cache, ipc('wallpaper', 'get', 'all'))

    def restarted():
        assert opened('Built-in')['key'] == builtin
        if args.favorites:
            assert wait_for('both controls after restart', lambda: json.loads(ipc('sourceProof', 'favoriteControls')),
                            lambda rows: len(rows) == 2)[0]['favorite'] is None
            assert Path(ipc('wallpaper', 'get', 'all')).name == 'big-sur-6.jpg'
        assert ipc('sourceProof', 'disable', builtin) == 'true'
        fallback = wait_for('disabled plugin falls back to Local Disk', selection, lambda row: row['active'] == 'Local Disk')
        assert fallback['key'] == builtin and fallback['menu'] == ['Local Disk']
        if args.favorites or args.configured_keys:
            assert Path(ipc('wallpaper', 'get', 'all')).name == 'big-sur-6.jpg'
        else:
            assert ipc('wallpaper', 'get', 'all') == str(second if args.hardware else first)

    boot('upgraded', upgraded)
    if case == 'default':
        boot('restarted', restarted)
    print(f'PASS: v0.14.0 {case} -> {local}, applied image and legacy settings preserved', flush=True)


def guest_key(*codes):
    print('KEY ' + ','.join(codes), flush=True)
    assert input() == 'INJECTED'


def drive_configured_local_keys(ipc, second):
    def browser():
        return json.loads(ipc('sourceProof', 'browserInfo'))

    wait_for('listing focus for configured keys', lambda: browser()['focus'])
    ipc('sourceProof', 'prepareCapture')
    guest_key('ctrl', 'f')
    wait_for('header focus', lambda: browser()['headerFocus'])
    guest_key('j')
    wait_for('configured navigation letter remains ordinary text in filter', browser,
             lambda row: row['headerFocus'] and row['headerText'] == 'j')
    guest_key('backspace')
    wait_for('filter cleared', lambda: browser()['headerText'] == '')
    ipc('sourceProof', 'focusBrowser')
    wait_for('listing focus restored', lambda: browser()['focus'])
    guest_key('home')
    wait_for('first folder selected', lambda: browser()['cursor'] == 0)
    guest_key('l')
    wait_for('configured Right moves the Local Disk cursor', browser, lambda row: row['cursor'] == 1)
    guest_key('home')
    guest_key('ctrl', 'a')
    wait_for('configured Ctrl+A activates the folder instead of selecting all', browser,
             lambda row: row['path'] == str(second.parent))
    guest_key('home')
    guest_key('backspace')
    wait_for('configured Backspace applies instead of going back', lambda: ipc('wallpaper', 'get', 'all') == str(second))
    assert browser()['path'] == str(second.parent)


def drive_configured_builtin_keys(ipc):
    wait_for('Built-in shows both files', lambda: json.loads(ipc('sourceProof', 'favoriteControls')), lambda rows: len(rows) == 2)
    guest_key('home')
    guest_key('l')
    guest_key('k')
    wait_for('configured Right and activation apply second Built-in picture',
             lambda: Path(ipc('wallpaper', 'get', 'all')).name == 'big-sur-6.jpg')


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
    key('home')
    key('ret')
    wait_for('opens the 1,000-picture folder', browser,
             lambda row: row['path'] == str(bulk) and row['count'] == 1000)
    # Ask the shell to measure itself from an owned child in the same PID namespace.
    assert ipc('sourceProof', 'sampleDescriptors', required=True) == 'true'
    report = wait_for('owned shell descriptor report', lambda: json.loads(ipc('sourceProof', 'descriptorReport')))
    assert 'error' not in report, report
    soft_limit, descriptors = report['limit'], report['count']
    assert soft_limit == 1024 and 0 < descriptors < soft_limit // 2, report
    print(f'PASS: 1,000 pictures, {descriptors}/{soft_limit} open descriptors (owned shell PID {report["pid"]}, '
          f'{report["namespace"]})', flush=True)


def exercise_favorite(ipc, env, root, label, path, browser_before=None):
    def current():
        return next((row for row in json.loads(ipc('sourceProof', 'favoriteControls')) if row['path'] == str(path)), None)

    def listing():
        return json.loads(ipc('sourceProof', 'browserInfo'))['rows']

    def click(row):
        print(f'CLICK {round(row["x"])} {round(row["y"])}', flush=True)
        assert input() == 'INJECTED'

    favorites_path = root / 'config/settings/wallpaper.json'

    def stored():
        return json.loads(favorites_path.read_text()).get('favorites', [])

    if browser_before is not None:
        assert listing() == browser_before
    off = wait_for(label + ' star', current)
    assert off['favorite'] is None, off
    wait_for('toolbar icons registered', lambda: ipc('sourceProof', 'prepareCapture') == 'true')
    subprocess.run(['grim', str(root / (label + '-before.png'))], env=env, check=True, timeout=10)
    click(off)
    on = wait_for(label + ' star and palette', current, lambda row: row and row['favorite'] and len(row['favorite']['paletteColors']) == 4)
    assert ipc('wallpaper', 'get', 'all') == str(path)
    saved = wait_for(label + ' persisted favorite', stored)
    assert len(saved) == 1 and saved[0]['path'] == str(path) and saved[0]['appearance'] == on['favorite']['appearance'], saved
    if browser_before is not None:
        assert listing() == [str(path), *browser_before[:-1]], listing()
    else:
        controls = json.loads(ipc('sourceProof', 'favoriteControls'))
        assert on['x'] == min(row['x'] for row in controls), controls
    subprocess.run(['grim', str(root / (label + '-favorite.png'))], env=env, check=True, timeout=10)
    click(on)
    wait_for(label + ' unstarred', current, lambda row: row and row['favorite'] is None)
    wait_for(label + ' removal persisted', stored, lambda rows: rows == [])
    assert ipc('wallpaper', 'get', 'all') == str(path)
    if browser_before is not None:
        assert listing() == browser_before, listing()
    print(f'PASS: {label} star, apply, palette, favorites-first ordering and persisted removal', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    profile_argument(parser)
    for name in ('source', 'release', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--hardware', action='store_true', help='exchange KEY/INJECTED with the VM input driver')
    parser.add_argument('--favorites', action='store_true', help='exchange CLICK/INJECTED with the VM input driver')
    parser.add_argument('--configured-keys', action='store_true', help='drive remapped navigation and activation in both built-ins')
    args = parser.parse_args()
    assert sum((args.hardware, args.favorites, args.configured_keys)) <= 1, 'run input lanes in separate profiles'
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
    if len(sys.argv) > 3 and sys.argv[1] == '--shell-worker':
        raise SystemExit(owned_shell_worker(Path(sys.argv[2]), sys.argv[3:]))
    main()
