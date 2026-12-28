#!/usr/bin/env python3
"""Guest-side gate: plugins.json v5 profile migration and built-in refresh (M14).

Run inside the verified niri guest only. For every fixture the script builds
a private profile, cold-starts a copy of --source twice (15 s each), and checks
the profile after each start. Legacy wallpaper packs come from --release.

--output receives small files only: logs, per-start profile inventories, copies
of the small settings and plugins.json files, and result.json (written last).
Exit 0: every check passed. Exit 1: at least one check failed. Exit 2: setup error.
"""
import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path
from tempfile import TemporaryDirectory

from guest_profile import activate_profile, profile_argument
from qml_probe import inject_probe, probe_owner_path

REGISTRY_URL = 'https://github.com/atmosphera-dev/atmosphera-plugins'
REGISTRY_HASH = '57e8d5'
START_SECONDS = 15
MARKER = 'OLD-COPY'
KEYS_FILE = 'plugins-v5-keys.json'
# Ends the shell when the migration runs this program on the matching path. Nothing but Quickshell is ended.
KILL_AT = '''#!/bin/sh
case "$*" in
  %s)
    shell=$PPID
    until case "$(readlink "/proc/$shell/exe")" in */qs|*/quickshell|*/.quickshell-wrapped) ;; *) false ;; esac; do
      shell=$(ps -o ppid= -p "$shell" | tr -d ' ')
      [ "${shell:-1}" -gt 1 ] || exit 99
    done
    kill -KILL "$shell"
    exit 1 ;;
esac
exec /usr/bin/%s "$@"
'''
SHIPPED_IDS = ['atmosphera-icons', 'builtin-wallpapers', 'demo-custom-lockscreen', 'local-disk']
LEGACY_WALLPAPER = 'atmosphera-wallpapers'
ERRORS = re.compile(r'ReferenceError|TypeError|Cannot assign to non-existent property|Component is not ready|'
                    r'Failed to load configuration|module .* is not installed|is not a type|QQuickColor')
OLD_NICON_VIEW = ('import QtQuick\n\n// Pre-0.8 lock screen view.\n'
                  'Item {\n    NIcon { icon: "lock" }\n}\n')
CATALOG_PROBE = '''
  Connections {
    target: Service
    function onAvailablePluginsUpdated() {
      const ids = Service.availablePlugins.filter(row => row.source?.url === Registry.builtinSourceUrl).map(row => row.id);
      console.info("PROFILE_BUILTIN_CATALOG: " + JSON.stringify(ids.sort()));
      profileReinstall();
    }
    function onAllPluginsLoaded() { profileReinstall(); }
  }
  property bool profileReinstalled: false
  function profileReinstall() {
    const key = Quickshell.env("PROFILE_REINSTALL");
    const row = Service.availablePlugins.find(row => Registry.generateCompositeKey(row.id, row.source?.url) === key);
    if (!row || profileReinstalled || !Service.getPluginAPI(key))
      return;
    profileReinstalled = true;
    Service.uninstallPlugin(key, removed => Service.installPlugin(row, false, installed => console.info("PROFILE_REINSTALLED: " + [removed, installed])));
  }
'''


class SetupError(Exception):
    pass


def sha(data):
    return hashlib.sha256(data).hexdigest()


def short_hash(url):
    return sha(url.encode())[:6]


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + '\n')


def write_section(cfg, name, value):
    path = cfg / 'settings' / (name + '.json')
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(value, bytes):
        path.write_bytes(value)
    else:
        write_json(path, value)


def write_plugins(cfg, version, sources, states):
    write_json(cfg / 'plugins.json', {'version': version, 'sources': sources, 'states': states})
    return (cfg / 'plugins.json').read_bytes()


def tree_of(root):
    """rel path -> sha256 for files, symlink target for links; top-level settings.json excluded."""
    out = {}
    for f in sorted(root.rglob('*')):
        rel = f.relative_to(root).as_posix()
        if rel == 'settings.json':
            continue
        if f.is_symlink():
            out[rel] = 'link:' + os.readlink(f)
        elif f.is_file():
            out[rel] = sha(f.read_bytes())
    return out


def inventory(root):
    """rel path -> sha256/mtime/size for every file under root (profile inventory)."""
    out = {}
    for f in sorted(root.rglob('*')):
        rel = f.relative_to(root).as_posix()
        if f.is_symlink():
            out[rel] = {'symlink': os.readlink(f)}
        elif f.is_file():
            st = f.stat()
            out[rel] = {'sha256': sha(f.read_bytes()), 'mtime_ns': st.st_mtime_ns, 'size': st.st_size}
    return out


def small_files(profile):
    """Small settings and plugins.json files copied to the output directory."""
    cfg = profile / 'config'
    picked = [cfg / 'plugins.json', cfg / 'settings.json']
    picked += sorted(cfg.glob('settings/*.json'))
    picked += sorted(cfg.glob('settings/plugins/*.json'))
    picked += sorted(cfg.glob('plugins/*/settings.json'))
    return {p.relative_to(cfg).as_posix(): p.read_bytes() for p in picked if p.is_file()}


def qs_pids():
    pids = []
    for d in glob.glob('/proc/[0-9]*'):
        try:
            if Path(d, 'comm').read_text().strip() not in ('qs', 'quickshell'):
                continue
            uid_line = next(x for x in Path(d, 'status').read_text().splitlines() if x.startswith('Uid:'))
            if int(uid_line.split()[1]) == 1000:
                pids.append(int(Path(d).name))
        except (OSError, StopIteration, ValueError):
            continue
    return pids


def shell_env(profile, guest, runtime):
    cfg, cache = profile / 'config', profile / 'cache'
    session = guest.session_environment()
    env = dict(os.environ, **session)
    return dict(env, XDG_RUNTIME_DIR=str(runtime), WAYLAND_DISPLAY=str(guest.session_runtime / guest.wayland_display),
                QT_FORCE_STDERR_LOGGING='1', ATMOSPHERA_CONFIG_DIR=str(cfg) + '/',
                ATMOSPHERA_CACHE_DIR=str(cache) + '/', ATMOSPHERA_SETTINGS_FILE=str(cfg / 'settings.json'),
                ATMOSPHERA_STATE_DIR=str(profile / 'state') + '/',
                ATMOSPHERA_DEBUG='0', ATMOSPHERA_UPGRADELOG_URL='http://127.0.0.1:9')


def check(res, name, cond, detail=''):
    res.append({'name': name, 'ok': bool(cond), 'detail': '' if cond else str(detail)[:900]})


def diff_dicts(got, want):
    keys = sorted(set(got or {}) | set(want or {}))
    return {k: {'got': (got or {}).get(k), 'want': (want or {}).get(k)}
            for k in keys if (got or {}).get(k) != (want or {}).get(k)}


class Ctx:
    def __init__(self, shell, runtime, out, guest, release, older_registry):
        self.shell = shell
        self.runtime = runtime
        self.out = out
        self.guest = guest
        self.release = release
        self.older_registry = older_registry
        self.shell_dir = str(shell)
        self.B = 'file://' + self.shell_dir + '/builtin/plugins'
        self.O = 'file://' + self.shell_dir + '/Plugins'
        self.H = short_hash(self.B)
        self.HO = short_hash(self.O)
        shipped = sorted(p.parent.name for p in (shell / 'builtin/plugins').glob('*/manifest.json'))
        if sorted(shipped) != sorted(SHIPPED_IDS):
            raise SetupError('shipped built-ins are %s, expected %s' % (shipped, SHIPPED_IDS))
        self.shipped_manifest = {i: (shell / 'builtin/plugins' / i / 'manifest.json').read_bytes() for i in SHIPPED_IDS}
        self.shipped_tree = {i: tree_of(shell / 'builtin/plugins' / i) for i in SHIPPED_IDS}
        self.shipped_enabled = {i: bool(json.loads(self.shipped_manifest[i]).get('defaultEnabled', False))
                                for i in SHIPPED_IDS}
        reg = (shell / 'Services/Plugins/Registry.qml').read_text()
        m = re.search(r'readonly property int currentVersion: (\d+)', reg)
        if not m:
            raise SetupError('currentVersion not found in Registry.qml')
        self.version = int(m.group(1))


def cold_start(ctx, profile, name, shell=None, programs=None, reinstall=''):
    """shell: another shell tree. programs: a directory of stand-ins, first on PATH. reinstall: the key of a
    plugin to uninstall and install again in this session."""
    shell = shell or ctx.shell
    before = qs_pids()
    if before:
        raise SetupError('quickshell already running before %s: %s' % (name, before))
    cmd = ['timeout', '--kill-after=5s', str(START_SECONDS), 'dbus-run-session', '--',
           'qs', '-p', str(shell / 'shell.qml')]
    with TemporaryDirectory(prefix='p5-', dir=ctx.guest.runtime_base) as runtime:
        env = dict(shell_env(profile, ctx.guest, runtime), PROFILE_REINSTALL=reinstall)
        if programs:
            env['PATH'] = '%s:%s' % (programs, env['PATH'])
        r = subprocess.run(cmd, cwd=str(shell), env=env, capture_output=True,
                           timeout=START_SECONDS + 60)
    text = (r.stdout + r.stderr).decode('utf-8', 'replace')
    (ctx.out_dir / (name + '.log')).write_text(text)
    deadline = time.monotonic() + 20
    while qs_pids() and time.monotonic() < deadline:
        time.sleep(1)
    return {'rc': r.returncode, 'log': text, 'leftover': qs_pids()}


def snapshot(ctx, profile, name):
    write_json(ctx.out_dir / (name + '-inventory.json'), inventory(profile))
    small = small_files(profile)
    for rel, data in small.items():
        dst = ctx.out_dir / (name + '-small') / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
    backups_dir = profile / 'config' / 'backups'
    backups = sorted(p.name for p in backups_dir.glob('*')) if backups_dir.is_dir() else []
    return {'small': small, 'backups': backups}


def expected_sources(ctx):
    return [('Built-in', ctx.B, True), ('Atmosphera Plugins', REGISTRY_URL, True)]


def check_first_start(ctx, exp, start, snap, res, tag):
    """Checks after a start that must leave the migrated (or fresh) layout."""
    rc, log = start['rc'], start['log']
    check(res, tag + ' ran the full %d s (exit 124)' % START_SECONDS, rc == 124, 'exit %s' % rc)
    check(res, tag + ' leaves no quickshell running', not start['leftover'], start['leftover'])
    m = ERRORS.search(log)
    check(res, tag + ' log has no error signature', m is None, m.group(0) if m else '')
    check(res, tag + ' log has no "NIcon is not a type"', 'NIcon is not a type' not in log, 'NIcon error')
    raw = snap['small'].get('plugins.json')
    if raw is None:
        check(res, tag + ' plugins.json exists', False, 'missing')
        return
    pj = json.loads(raw)
    check(res, tag + ' plugins.json version is current (%d)' % ctx.version,
          pj.get('version') == ctx.version, pj.get('version'))
    got_sources = [(s.get('name'), s.get('url'), s.get('enabled')) for s in pj.get('sources', [])]
    check(res, tag + ' sources: Built-in and Atmosphera Plugins',
          got_sources == expected_sources(ctx), got_sources)
    check(res, tag + ' states match the expected layout', pj.get('states') == exp['states'],
          diff_dicts(pj.get('states'), exp['states']))
    catalogs = re.findall(r'PROFILE_BUILTIN_CATALOG: (\[[^\n]*\])', log)
    ids = json.loads(catalogs[-1]) if catalogs else None
    check(res, tag + ' Available model advertises exactly the shipped Built-in ids', ids == SHIPPED_IDS, ids)
    for key, tree in exp['registry'].items():
        got = tree_of(installed_payload(ctx.runtime_profile / 'config/plugins' / key))
        check(res, tag + ' registry folder %s unchanged' % key, got == tree,
              'files differ: %s' % sorted(set(got) ^ set(tree)))
    for bid in exp['built_in_ids']:
        key = ctx.H + ':' + bid
        got = tree_of(installed_payload(ctx.runtime_profile / 'config/plugins' / key))
        check(res, tag + ' folder %s matches shipped copy' % key, got == ctx.shipped_tree[bid],
              'files differ: %s' % sorted(k for k in set(got) | set(ctx.shipped_tree[bid])
                                          if got.get(k) != ctx.shipped_tree[bid].get(k))[:8])
    plugins_dir = ctx.runtime_profile / 'config/plugins'
    names = sorted(p.name for p in plugins_dir.glob('*')) if plugins_dir.is_dir() else []
    preserved = exp.get('preserved', {})
    leftovers = [n for n in names if n not in preserved and (n.startswith('builtin:') or any(n.endswith(':' + r) for r in exp['retired']))]
    check(res, tag + ' no builtin: or retired folders remain', not leftovers, leftovers)
    stale = [k for k in pj.get('states', {}) if k not in preserved and (k.startswith('builtin:') or any(k.endswith(':' + r) for r in exp['retired']))]
    check(res, tag + ' no builtin: or retired states remain', not stale, stale)
    for key, expected in preserved.items():
        check(res, tag + ' preserved legacy wallpaper pack is byte-identical: ' + key,
              tree_of(plugins_dir / key) == expected, 'legacy payload changed')
    if exp['lock'] is not None:
        lock = None
        path = ctx.runtime_profile / 'config/settings/general.json'
        if path.is_file():
            lock = json.loads(path.read_text()).get('lockScreenPlugin')
        check(res, tag + ' general.lockScreenPlugin is %s' % exp['lock'], lock == exp['lock'], lock)
    for needle in exp['log_has']:
        check(res, tag + ' log has "%s"' % needle, needle in log, 'not logged')
    if exp['backup']:
        dirs = [b for b in snap['backups'] if b.startswith('plugins-v5-')]
        check(res, tag + ' v5 backup directory exists', len(dirs) == 1, snap['backups'])
        if dirs and exp['input_plugins'] is not None:
            saved = ctx.runtime_profile / 'config/backups' / dirs[0] / 'plugins.json'
            same = saved.is_file() and saved.read_bytes() == exp['input_plugins']
            check(res, tag + ' backup plugins.json is the pre-migration file', same, 'differs or missing')
    else:
        check(res, tag + ' no v5 backup on a fresh profile', not any(b.startswith('plugins-v5-') for b in snap['backups']),
              snap['backups'])
    if exp.get('extra'):
        exp['extra'](ctx, res, tag)


def check_second_start(start1, snap1, start2, snap2, res):
    check(res, 'start 2 ran the full %d s (exit 124)' % START_SECONDS, start2['rc'] == 124, 'exit %s' % start2['rc'])
    check(res, 'start 2 leaves no quickshell running', not start2['leftover'], start2['leftover'])
    m = ERRORS.search(start2['log'])
    check(res, 'start 2 log has no error signature', m is None, m.group(0) if m else '')
    check(res, 'start 2 plugins.json byte-identical to start 1',
          snap2['small'].get('plugins.json') == snap1['small'].get('plugins.json'), 'plugins.json changed')
    same = snap2['small'] == snap1['small']
    changed = sorted(k for k in set(snap1['small']) | set(snap2['small'])
                     if snap1['small'].get(k) != snap2['small'].get(k))
    check(res, 'start 2 settings and plugin settings byte-identical to start 1', same, changed)
    check(res, 'start 2 creates no new backup', snap2['backups'] == snap1['backups'], snap2['backups'])


def run_layout_fixture(ctx, name, build):
    """Build, start twice, check: the layout and the no-change rule."""
    res = []
    prof = ctx.runtime_profile
    exp = build(ctx, prof)
    start1 = cold_start(ctx, prof, 'start1')
    snap1 = snapshot(ctx, prof, 'start1')
    check_first_start(ctx, exp, start1, snap1, res, 'start 1')
    start2 = cold_start(ctx, prof, 'start2')
    snap2 = snapshot(ctx, prof, 'start2')
    check_second_start(start1, snap1, start2, snap2, res)
    return res


def setup_profile(ctx, name):
    ctx.out_dir = ctx.out / name
    ctx.out_dir.mkdir(parents=True)
    ctx.runtime_profile = ctx.runtime / 'profiles' / name
    (ctx.runtime_profile / 'config').mkdir(parents=True)
    (ctx.runtime_profile / 'cache').mkdir(parents=True)
    return ctx.runtime_profile


REG_SOURCE = {'name': 'Atmosphera Plugins', 'url': REGISTRY_URL, 'enabled': True}
REG_FOLDERS = [('57e8d5:pomodoro', 'pomodoro'), ('57e8d5:weather', 'weather'), ('digest-watcher', 'digest-watcher')]


def reg_states():
    return {
        '57e8d5:pomodoro': {'enabled': True, 'sourceUrl': REGISTRY_URL},
        '57e8d5:weather': {'enabled': False, 'sourceUrl': REGISTRY_URL},
        'digest-watcher': {'enabled': True, 'sourceUrl': None},
    }


def manifest_for(mid):
    return {'id': mid, 'name': mid, 'version': '1.0.0', 'author': 'M14 fixture',
            'description': 'Synthetic fixture plugin', 'entryPoints': {}}


def put_builtin_copy(ctx, dst, shipped_id, marker=False):
    tree = ctx.release if shipped_id == LEGACY_WALLPAPER else ctx.shell
    shutil.copytree(tree / 'builtin/plugins' / shipped_id, dst, symlinks=True)
    if marker:
        (dst / MARKER).write_text('pre-migration copy\n')


def installed_payload(folder):
    selection = folder / '.versions.json'
    if not selection.is_file():
        return folder
    selected = json.loads(selection.read_bytes())['active']
    if not isinstance(selected, str) or not re.fullmatch(r'\d+\.\d+\.\d+', selected):
        raise SetupError('invalid serving revision for ' + str(folder))
    return folder / selected


def put_manifest_dir(dst, mid, marker=False):
    dst.mkdir(parents=True)
    write_json(dst / 'manifest.json', manifest_for(mid))
    if marker:
        (dst / MARKER).write_text('pre-migration copy\n')


def put_registry(plugins):
    trees = {}
    for key, mid in REG_FOLDERS:
        put_manifest_dir(plugins / key, mid)
        trees[key] = tree_of(plugins / key)
    return trees


def expect(ctx, states, lock, built_in_ids, log_has, backup=True, input_plugins=None, retired=(), extra=None):
    return {'states': states, 'registry': reg_trees_cache(ctx), 'built_in_ids': built_in_ids,
            'retired': list(retired), 'lock': lock, 'log_has': log_has, 'backup': backup,
            'input_plugins': input_plugins, 'extra': extra}


def reg_trees_cache(ctx):
    return ctx.reg_trees


def layout_states(ctx, enabled):
    """Expected final states: the built-ins in `enabled` (id -> enabled) under the current key, plus registry."""
    with_sources = {'builtin-wallpapers': True, 'local-disk': True, **enabled}
    out = {ctx.H + ':' + i: {'enabled': e, 'sourceUrl': ctx.B} for i, e in with_sources.items()}
    out.update(reg_states())
    return out


def common_log(ctx, extra=()):
    return ['Plugin loaded: %s:demo-custom-lockscreen' % ctx.H] + list(extra)


def build_user_shaped(ctx, prof):
    """Fixture 1: a v4 profile with builtin: keys, a retired built-in, an old NIcon view, registry plugins, unsourced plugin."""
    cfg = prof / 'config'
    plugins = cfg / 'plugins'
    B = ctx.B
    states = {
        'builtin:atmosphera-icons': {'enabled': True, 'sourceUrl': B},
        'builtin:atmosphera-wallpapers': {'enabled': False, 'sourceUrl': B},
        'builtin:demo-custom-lockscreen': {'enabled': True, 'sourceUrl': B},
        'builtin:noctalia-icons-legacy': {'enabled': True, 'sourceUrl': B},
    }
    states.update(reg_states())
    put_builtin_copy(ctx, plugins / 'builtin:atmosphera-icons', 'atmosphera-icons', marker=True)
    put_builtin_copy(ctx, plugins / 'builtin:atmosphera-wallpapers', 'atmosphera-wallpapers')
    put_builtin_copy(ctx, plugins / 'builtin:demo-custom-lockscreen', 'demo-custom-lockscreen')
    (plugins / 'builtin:demo-custom-lockscreen' / 'LockScreenView.qml').write_text(OLD_NICON_VIEW)
    put_manifest_dir(plugins / 'builtin:noctalia-icons-legacy', 'noctalia-icons-legacy', marker=True)
    ctx.reg_trees = put_registry(plugins)
    raw = write_plugins(cfg, 4, [REG_SOURCE], states)
    write_section(cfg, 'general', {'lockScreenPlugin': 'builtin:demo-custom-lockscreen',
                                   'showChangelogOnStartup': False})
    write_section(cfg, 'bar', {'widgets': {'left': [{'id': 'plugin:57e8d5:pomodoro'}], 'center': [], 'right': []}})
    want = layout_states(ctx, {'atmosphera-icons': True, 'demo-custom-lockscreen': True})
    want['builtin:atmosphera-wallpapers'] = states['builtin:atmosphera-wallpapers']

    def bar_extra(ctx, res, tag):
        bar = json.loads((ctx.runtime_profile / 'config/settings/bar.json').read_text())
        widgets = bar.get('widgets')
        want_widgets = {'left': [{'id': 'plugin:57e8d5:pomodoro'}], 'center': [], 'right': []}
        check(res, tag + ' bar.widgets (left, center, right) equal the fixture input',
              widgets == want_widgets, widgets)
        folder = plugins / 'digest-watcher'
        selection = folder / '.versions.json'
        selected = json.loads(selection.read_bytes()) if selection.is_file() else None
        entries = {path.name for path in folder.iterdir()}
        data = folder / 'data'
        check(res, tag + ' unsourced digest-watcher has only its preserved payload and version-store files',
              entries == {'1.0.0', '.versions.json', 'data'} and data.is_dir() and not any(data.iterdir())
              and selected == {'active': '1.0.0', 'previous': None, 'activationId': 1}, (entries, selected))
    result = expect(ctx, want, ctx.H + ':demo-custom-lockscreen', list(SHIPPED_IDS),
                  common_log(ctx, ['rekeyed builtin:demo-custom-lockscreen',
                                   'removed retired built-in plugin builtin:noctalia-icons-legacy',
                                   'digest-watcher is a local plugin without a source']),
                  input_plugins=raw, retired=['noctalia-icons-legacy'], extra=bar_extra)
    result['preserved'] = {'builtin:atmosphera-wallpapers': tree_of(plugins / 'builtin:atmosphera-wallpapers')}
    return result


def build_pre06_hashes(ctx, prof):
    """Fixture 2: built-in keys hashed from file://<shellDir>/Plugins, sourceUrl the old payload path."""
    cfg = prof / 'config'
    plugins = cfg / 'plugins'
    O, HO = ctx.O, ctx.HO
    states = {
        HO + ':atmosphera-icons': {'enabled': True, 'sourceUrl': O},
        HO + ':atmosphera-wallpapers': {'enabled': False, 'sourceUrl': O},
        HO + ':demo-custom-lockscreen': {'enabled': True, 'sourceUrl': O},
    }
    states.update(reg_states())
    put_builtin_copy(ctx, plugins / (HO + ':atmosphera-icons'), 'atmosphera-icons', marker=True)
    put_builtin_copy(ctx, plugins / (HO + ':atmosphera-wallpapers'), 'atmosphera-wallpapers')
    put_builtin_copy(ctx, plugins / (HO + ':demo-custom-lockscreen'), 'demo-custom-lockscreen')
    ctx.reg_trees = put_registry(plugins)
    raw = write_plugins(cfg, 4, [REG_SOURCE], states)
    write_section(cfg, 'general', {'lockScreenPlugin': HO + ':demo-custom-lockscreen',
                                   'showChangelogOnStartup': False})
    want = layout_states(ctx, {'atmosphera-icons': True, 'demo-custom-lockscreen': True})
    key = HO + ':atmosphera-wallpapers'
    want[key] = states[key]
    result = expect(ctx, want, ctx.H + ':demo-custom-lockscreen', list(SHIPPED_IDS),
                  common_log(ctx, ['rekeyed ' + HO + ':demo-custom-lockscreen']), input_plugins=raw)
    result['preserved'] = {key: tree_of(plugins / key)}
    return result


def build_duplicate(ctx, prof):
    """Fixture 3: builtin: and current keys both exist; the current one is kept, the old one dropped."""
    cfg = prof / 'config'
    plugins = cfg / 'plugins'
    B, H = ctx.B, ctx.H
    states = {
        'builtin:demo-custom-lockscreen': {'enabled': False, 'sourceUrl': B},
        H + ':demo-custom-lockscreen': {'enabled': True, 'sourceUrl': B},
    }
    states.update(reg_states())
    put_builtin_copy(ctx, plugins / 'builtin:demo-custom-lockscreen', 'demo-custom-lockscreen', marker=True)
    put_builtin_copy(ctx, plugins / (H + ':demo-custom-lockscreen'), 'demo-custom-lockscreen')
    ctx.reg_trees = put_registry(plugins)
    raw = write_plugins(cfg, 4, [REG_SOURCE], states)
    write_section(cfg, 'general', {'lockScreenPlugin': 'builtin:demo-custom-lockscreen',
                                   'showChangelogOnStartup': False})
    want = layout_states(ctx, {'demo-custom-lockscreen': True})
    return expect(ctx, want, H + ':demo-custom-lockscreen', ['demo-custom-lockscreen', 'builtin-wallpapers', 'local-disk'],
                  common_log(ctx, ['dropped builtin:demo-custom-lockscreen']), input_plugins=raw)


SETTINGS_FILE_BYTES = b'{"showMediaControls": false}\n'
CONFIG_FILE_BYTES = b'{"theme": "kept"}\n'
LEGACY_IN_DIR_BYTES = b'{"showSessionButtons": false, "legacy": true}\n'
DEMO_OLD = 'builtin:demo-custom-lockscreen'


def build_settings_refs(ctx, prof):
    """Fixture 4: old keys in bar, screen overrides, control-centre shortcuts, desktop monitors, lock screen,
    and the per-plugin settings file, its .config sibling and a legacy in-dir settings.json."""
    cfg = prof / 'config'
    plugins = cfg / 'plugins'
    B, H = ctx.B, ctx.H
    states = {
        'builtin:atmosphera-icons': {'enabled': True, 'sourceUrl': B},
        DEMO_OLD: {'enabled': True, 'sourceUrl': B},
    }
    states.update(reg_states())
    put_builtin_copy(ctx, plugins / 'builtin:atmosphera-icons', 'atmosphera-icons', marker=True)
    put_builtin_copy(ctx, plugins / DEMO_OLD, 'demo-custom-lockscreen')
    (plugins / DEMO_OLD / 'settings.json').write_bytes(LEGACY_IN_DIR_BYTES)
    ctx.reg_trees = put_registry(plugins)
    raw = write_plugins(cfg, 4, [REG_SOURCE], states)
    (cfg / 'settings/plugins').mkdir(parents=True)
    write_section(cfg, 'plugins/' + DEMO_OLD, SETTINGS_FILE_BYTES)
    write_section(cfg, 'plugins/' + DEMO_OLD + '.config', CONFIG_FILE_BYTES)
    write_section(cfg, 'general', {'lockScreenPlugin': DEMO_OLD, 'showChangelogOnStartup': False})
    write_section(cfg, 'bar', {
        'widgets': {'left': [{'id': 'plugin:' + DEMO_OLD, 'instanceSettings': {'tint': 'warm'},
                              'customTag': 'keep-me'}, {'id': 'Clock'}],
                    'center': [], 'right': [{'id': 'plugin:57e8d5:pomodoro'}]},
        'screenOverrides': [{'name': 'DP-1', 'widgets': {
            'left': [{'id': 'plugin:builtin:atmosphera-icons'}], 'center': [], 'right': []}}]})
    write_section(cfg, 'controlCenter', {'shortcuts': {
        'left': [{'id': 'plugin:' + DEMO_OLD}, {'id': 'Network'}], 'right': []}})
    write_section(cfg, 'desktopWidgets', {'monitorWidgets': [{'name': 'DP-1', 'widgets': [
        {'id': 'plugin:' + DEMO_OLD, 'instanceSettings': {'x': 1}, 'customTag': 'mon'}]}]})
    want = layout_states(ctx, {'atmosphera-icons': True, 'demo-custom-lockscreen': True})

    def settings_extra(ctx, res, tag):
        def load(section):
            p = ctx.runtime_profile / 'config/settings' / (section + '.json')
            return json.loads(p.read_text()) if p.is_file() else None
        bar = load('bar') or {}
        left = bar.get('widgets', {}).get('left', [])
        check(res, tag + ' bar placement rewritten, instanceSettings and customTag kept',
              left[:1] == [{'id': 'plugin:' + H + ':demo-custom-lockscreen', 'instanceSettings': {'tint': 'warm'},
                            'customTag': 'keep-me'}] and left[1:] == [{'id': 'Clock'}], left)
        check(res, tag + ' bar.widgets.center unchanged', bar.get('widgets', {}).get('center') == [],
              bar.get('widgets', {}).get('center'))
        check(res, tag + ' bar.widgets.right unchanged',
              bar.get('widgets', {}).get('right') == [{'id': 'plugin:57e8d5:pomodoro'}],
              bar.get('widgets', {}).get('right'))
        ov = bar.get('screenOverrides', [])
        check(res, tag + ' screen override placement rewritten', ov and ov[0].get('name') == 'DP-1' and
              ov[0]['widgets']['left'] == [{'id': 'plugin:' + H + ':atmosphera-icons'}], ov)
        cc = (load('controlCenter') or {}).get('shortcuts', {}).get('left')
        check(res, tag + ' control-centre shortcut rewritten, Network kept',
              cc == [{'id': 'plugin:' + H + ':demo-custom-lockscreen'}, {'id': 'Network'}], cc)
        mon = ((load('desktopWidgets') or {}).get('monitorWidgets') or [{}])[0].get('widgets')
        check(res, tag + ' monitor widget rewritten, instanceSettings and customTag kept',
              mon == [{'id': 'plugin:' + H + ':demo-custom-lockscreen', 'instanceSettings': {'x': 1},
                       'customTag': 'mon'}], mon)
        sdir = ctx.runtime_profile / 'config/settings/plugins'
        new_s, new_c = sdir / (H + ':demo-custom-lockscreen.json'), sdir / (H + ':demo-custom-lockscreen.config.json')
        check(res, tag + ' plugin settings file moved, bytes identical',
              new_s.is_file() and new_s.read_bytes() == SETTINGS_FILE_BYTES, 'missing or changed')
        check(res, tag + ' plugin .config file moved, bytes identical',
              new_c.is_file() and new_c.read_bytes() == CONFIG_FILE_BYTES, 'missing or changed')
        check(res, tag + ' old settings file names gone',
              not any(p.name.startswith('builtin:') for p in sdir.glob('*')), sorted(p.name for p in sdir.glob('*')))
        legacy = ctx.runtime_profile / 'config/plugins' / (H + ':demo-custom-lockscreen') / 'settings.json'
        check(res, tag + ' legacy in-dir settings.json byte-identical under the new key',
              legacy.is_file() and legacy.read_bytes() == LEGACY_IN_DIR_BYTES, 'missing or changed')
    return expect(ctx, want, H + ':demo-custom-lockscreen', list(SHIPPED_IDS),
                  common_log(ctx, ['rekeyed ' + DEMO_OLD, 'rekeyed builtin:atmosphera-icons']),
                  input_plugins=raw, extra=settings_extra)


def pending_keys(ctx, prof):
    path = prof / 'config' / KEYS_FILE
    return json.loads(path.read_bytes()) if path.is_file() else None


def moved_keys(ctx):
    return {'builtin:' + i: ctx.H + ':' + i for i in ('atmosphera-icons', 'demo-custom-lockscreen')}


def start_without_bar_save(ctx, prof, res):
    """Start 1 of the settings fixture while bar.json can't be written: the keys move, one reference file doesn't."""
    return block_bar_save(ctx, prof, build_settings_refs(ctx, prof), res)


def block_bar_save(ctx, prof, exp, res):
    bar = prof / 'config/settings/bar.json'
    before = bar.read_bytes()
    blocked = prof / 'blocked'
    blocked.mkdir()
    bar.rename(blocked / 'bar.json')
    bar.symlink_to(blocked / 'bar.json')
    blocked.chmod(0o555)
    try:
        start1 = cold_start(ctx, prof, 'start1')
        snap1 = snapshot(ctx, prof, 'start1')
    finally:
        blocked.chmod(0o755)
    check(res, 'start 1 ran the full %d s (exit 124)' % START_SECONDS, start1['rc'] == 124, 'exit %s' % start1['rc'])
    check(res, 'start 1 could not save the bar', bar.read_bytes() == before, 'the fault did not hold')
    kept = json.loads(snap1['small']['plugins.json'])
    check(res, 'start 1 leaves the migration pending', kept.get('version') == 4, kept.get('version'))
    check(res, 'start 1 moved the plugin keys', set(moved_keys(ctx).values()) <= set(kept['states']), sorted(kept['states']))
    check(res, 'start 1 keeps the old-to-new keys', pending_keys(ctx, prof) == moved_keys(ctx), pending_keys(ctx, prof))
    # That start already did and logged the file moves.
    exp['log_has'] = common_log(ctx)
    return exp


def finish_start(ctx, prof, exp, res, number):
    """A start that has to end with the whole migration done and nothing owed."""
    name = 'start%d' % number
    start = cold_start(ctx, prof, name)
    snap = snapshot(ctx, prof, name)
    check_first_start(ctx, exp, start, snap, res, 'start %d' % number)
    check(res, 'start %d owes no references' % number, not (prof / 'config' / KEYS_FILE).exists(), 'key map still there')
    return snap


def run_unsaved_references(ctx, prof):
    """Fixture 7: one settings file can't be written during the migration. The old-to-new keys must outlive
    that start, and the next one must finish the rewrite."""
    res = []
    exp = start_without_bar_save(ctx, prof, res)
    finish_start(ctx, prof, exp, res, 2)
    return res


def shell_elsewhere(ctx):
    """The same shell installed at another path, and the source hash it gives its built-in plugins."""
    elsewhere = ctx.runtime / 'elsewhere'
    if not elsewhere.exists():
        shutil.copytree(ctx.shell, elsewhere, symlinks=True)
    return elsewhere, short_hash('file://%s/builtin/plugins' % elsewhere)


def older_registry_start(ctx, prof, shell, res):
    """Start 2: the released registry opens the unfinished profile and saves it as finished."""
    target = shell / 'Services/Plugins/Registry.qml'
    current = target.read_bytes()
    target.write_bytes(ctx.older_registry)
    try:
        start = cold_start(ctx, prof, 'start2', shell=shell)
        snap = snapshot(ctx, prof, 'start2')
    finally:
        target.write_bytes(current)
    check(res, 'the older shell ran the full %d s (exit 124)' % START_SECONDS, start['rc'] == 124, 'exit %s' % start['rc'])
    saved = json.loads(snap['small']['plugins.json'])
    check(res, 'the older shell saved plugins.json as finished', saved.get('version') == 7, saved.get('version'))
    return saved


def run_downgrade(ctx, prof):
    """Fixture 9: an older shell uses the unfinished profile before this one comes back."""
    res = []
    exp = start_without_bar_save(ctx, prof, res)
    older_registry_start(ctx, prof, ctx.shell, res)
    check(res, 'the older shell leaves the old bar references',
          b'plugin:builtin:atmosphera-icons' in (prof / 'config/settings/bar.json').read_bytes(), 'already rewritten')
    finish_start(ctx, prof, exp, res, 3)
    return res


def run_downgrade_elsewhere(ctx, prof):
    """Fixture 10: the older shell is installed somewhere else, so it moves the built-in keys once more."""
    res = []
    start_without_bar_save(ctx, prof, res)
    elsewhere, moved = shell_elsewhere(ctx)
    states = older_registry_start(ctx, prof, elsewhere, res)['states']
    check(res, 'the older shell moved the keys again',
          moved + ':atmosphera-icons' in states and ctx.H + ':atmosphera-icons' not in states, sorted(states))
    # One reference names the key in between: this shell saved it, the older one didn't.
    write_section(prof / 'config', 'controlCenter', {'shortcuts': {
        'left': [{'id': 'plugin:%s:demo-custom-lockscreen' % ctx.H}], 'right': []}})
    start3 = cold_start(ctx, prof, 'start3')
    snap3 = snapshot(ctx, prof, 'start3')
    check(res, 'start 3 ran the full %d s (exit 124)' % START_SECONDS, start3['rc'] == 124, 'exit %s' % start3['rc'])
    shortcuts = json.loads(snap3['small']['settings/controlCenter.json'])['shortcuts']['left']
    check(res, 'start 3 follows the key in between',
          shortcuts == [{'id': 'plugin:%s:demo-custom-lockscreen' % moved}], shortcuts)
    bar = json.loads(snap3['small']['settings/bar.json'])
    check(res, 'start 3 bar placement leads to the plugin that is there', bar['widgets']['left'] == [
        {'id': 'plugin:%s:demo-custom-lockscreen' % moved, 'instanceSettings': {'tint': 'warm'}, 'customTag': 'keep-me'},
        {'id': 'Clock'}], bar['widgets']['left'])
    check(res, 'start 3 screen override leads to the plugin that is there',
          bar['screenOverrides'][0]['widgets']['left'] == [{'id': 'plugin:%s:atmosphera-icons' % moved}], bar['screenOverrides'])
    check(res, 'start 3 owes no references', pending_keys(ctx, prof) is None, pending_keys(ctx, prof))
    return res


def killed_start(ctx, prof, program, pattern, res):
    """Start 1 ends without warning when the migration reaches this program call."""
    stand_ins = prof / 'bin'
    stand_ins.mkdir()
    (stand_ins / program).write_text(KILL_AT % (pattern, program))
    (stand_ins / program).chmod(0o755)
    start = cold_start(ctx, prof, 'start1', programs=stand_ins)
    snapshot(ctx, prof, 'start1')
    check(res, 'start 1 was killed on the way', start['rc'] != 124, 'exit %s' % start['rc'])
    check(res, 'start 1 left the key map', pending_keys(ctx, prof) == moved_keys(ctx), pending_keys(ctx, prof))
    shutil.rmtree(prof / 'config/backups', ignore_errors=True)


def run_killed_after_keys(ctx, prof):
    """Fixture 11: killed once the key map is on disk, before any key moved."""
    res = []
    exp = build_settings_refs(ctx, prof)
    # The directory is synced last, after the file has its name.
    killed_start(ctx, prof, 'sync', '*/config', res)
    check(res, 'start 1 did not touch plugins.json',
          (prof / 'config/plugins.json').read_bytes() == exp['input_plugins'], 'changed')
    check(res, 'start 1 moved no folder', (prof / 'config/plugins' / DEMO_OLD).is_dir(), 'old folder gone')
    finish_start(ctx, prof, exp, res, 2)
    return res


def run_killed_before_removal(ctx, prof):
    """Fixture 12: killed once the settings and plugins.json are saved, before the key map goes. Then the same
    after a finished start."""
    res = []
    exp = build_settings_refs(ctx, prof)
    killed_start(ctx, prof, 'rm', '*' + KEYS_FILE, res)
    check(res, 'start 1 saved the references first',
          b'builtin:' not in (prof / 'config/settings/bar.json').read_bytes(), 'old keys in bar.json')
    states = json.loads((prof / 'config/plugins.json').read_bytes())['states']
    check(res, 'start 1 saved plugins.json first', set(moved_keys(ctx).values()) <= set(states)
          and not set(moved_keys(ctx)) & set(states), sorted(states))
    # Nothing is left to move, so there is no new backup either.
    exp.update(log_has=common_log(ctx), backup=False)
    snap2 = finish_start(ctx, prof, exp, res, 2)
    write_json(prof / 'config' / KEYS_FILE, moved_keys(ctx))
    snap3 = finish_start(ctx, prof, exp, res, 3)
    changed = sorted(k for k in set(snap2['small']) | set(snap3['small'])
                     if snap2['small'].get(k) != snap3['small'].get(k))
    check(res, 'repeating a finished rewrite changes no file', not changed, changed)
    return res


def run_unwritable_keys(ctx, prof):
    """Fixture 13: the key map can't be written, so no key may move."""
    res = []
    exp = build_settings_refs(ctx, prof)
    settings = {p: p.read_bytes() for p in (prof / 'config/settings').glob('*.json')}
    obstacle = prof / 'config' / (KEYS_FILE + '.new')
    obstacle.mkdir()
    start1 = cold_start(ctx, prof, 'start1')
    snap1 = snapshot(ctx, prof, 'start1')
    check(res, 'start 1 ran the full %d s (exit 124)' % START_SECONDS, start1['rc'] == 124, 'exit %s' % start1['rc'])
    check(res, 'start 1 reports it', 'could not keep the old keys' in start1['log'], 'not logged')
    kept = json.loads(snap1['small']['plugins.json'])
    check(res, 'start 1 leaves the plugin keys and the version',
          kept['version'] == 4 and set(moved_keys(ctx)) <= set(kept['states'])
          and not set(moved_keys(ctx).values()) & set(kept['states']), kept)
    check(res, 'start 1 leaves the old folder', (prof / 'config/plugins' / DEMO_OLD).is_dir(), 'gone')
    changed = [p.name for p, data in settings.items() if b'builtin:' in data and b'builtin:' not in p.read_bytes()]
    check(res, 'start 1 leaves the references', not changed, changed)
    obstacle.rmdir()
    shutil.rmtree(prof / 'config/backups')
    # The registry was saved in between, so the new backup is of that file.
    exp['input_plugins'] = (prof / 'config/plugins.json').read_bytes()
    finish_start(ctx, prof, exp, res, 2)
    return res


def run_unusable_keys(ctx, prof):
    """Fixture 14: a key map file that holds no map, or can't be read, is reported and kept."""
    res = []
    report = 'ignoring an unreadable or invalid key map'
    exp = build_settings_refs(ctx, prof)
    broken = b'{"builtin:demo-custom-lockscreen": "aa'
    path = prof / 'config' / KEYS_FILE
    path.write_bytes(broken)
    exp['log_has'] = exp['log_has'] + [report]
    snap1 = finish_start(ctx, prof, exp, res, 1)
    kept = [p.read_bytes() for p in path.parent.glob(KEYS_FILE + '.invalid-*')]
    check(res, 'start 1 kept the broken file beside its own', kept == [broken], kept)
    valid = json.dumps(moved_keys(ctx)).encode()
    for number, data, mode in ((2, broken, 0o644), (3, valid, 0o000)):
        path.write_bytes(data)
        path.chmod(mode)
        start = cold_start(ctx, prof, 'start%d' % number)
        path.chmod(0o644)
        snap = snapshot(ctx, prof, 'start%d' % number)
        check(res, 'start %d ran the full %d s (exit 124)' % (number, START_SECONDS), start['rc'] == 124, 'exit %s' % start['rc'])
        check(res, 'start %d reports it' % number, report in start['log'], 'not logged')
        check(res, 'start %d keeps the file' % number, path.read_bytes() == data, 'changed')
        check(res, 'start %d loads the plugins' % number, common_log(ctx)[0] in start['log'], 'not loaded')
        check(res, 'start %d changes nothing else' % number, snap['small'] == snap1['small'], 'files changed')
    return res


def run_gone_plugin(ctx, prof):
    """Fixture 15: a pending old key whose plugin is gone. Its placement stays; the others are rewritten."""
    res = []
    exp = build_settings_refs(ctx, prof)
    finish_start(ctx, prof, exp, res, 1)
    write_json(prof / 'config' / KEYS_FILE, {**moved_keys(ctx), 'builtin:gone': ctx.H + ':gone'})
    left = [{'id': 'plugin:builtin:gone'}, {'id': 'plugin:builtin:atmosphera-icons'}]
    write_section(prof / 'config', 'bar', {'widgets': {'left': left, 'center': [], 'right': []}})
    start2 = cold_start(ctx, prof, 'start2')
    snap2 = snapshot(ctx, prof, 'start2')
    check(res, 'start 2 ran the full %d s (exit 124)' % START_SECONDS, start2['rc'] == 124, 'exit %s' % start2['rc'])
    got = json.loads(snap2['small']['settings/bar.json'])['widgets']['left']
    check(res, 'start 2 rewrites only what leads somewhere',
          got == [left[0], {'id': 'plugin:%s:atmosphera-icons' % ctx.H}], got)
    check(res, 'start 2 names the key it left', 'a placement still names builtin:gone' in start2['log'], 'not logged')
    check(res, 'start 2 owes no references', pending_keys(ctx, prof) is None, pending_keys(ctx, prof))
    return res


def run_unsaved_registry(ctx, prof):
    """Fixture 8: everything was migrated, but the last write of plugins.json never landed. Repeating the
    migration must change nothing else."""
    res = []
    exp = build_settings_refs(ctx, prof)
    start1 = cold_start(ctx, prof, 'start1')
    snap1 = snapshot(ctx, prof, 'start1')
    check_first_start(ctx, exp, start1, snap1, res, 'start 1')
    (prof / 'config/plugins.json').write_bytes(exp['input_plugins'])
    shutil.rmtree(prof / 'config/backups')
    start2 = cold_start(ctx, prof, 'start2')
    snap2 = snapshot(ctx, prof, 'start2')
    check_first_start(ctx, exp, start2, snap2, res, 'start 2')
    changed = sorted(k for k in set(snap1['small']) | set(snap2['small'])
                     if snap1['small'].get(k) != snap2['small'].get(k))
    check(res, 'the repeated migration ends with the same files', not changed, changed)
    return res


def build_fresh(ctx, prof):
    """Fixtures 5 and 6: no profile; seed all four shipped built-ins at the current version."""
    ctx.reg_trees = {}
    want = {ctx.H + ':' + i: {'enabled': ctx.shipped_enabled[i], 'sourceUrl': ctx.B} for i in SHIPPED_IDS}
    return expect(ctx, want, None, list(SHIPPED_IDS), common_log(ctx), backup=False)


def run_fresh_content_refresh(ctx, prof):
    """Fixture 6: activate the shipped update over an older bundled revision on restart."""
    res = []
    exp = build_fresh(ctx, prof)
    start1 = cold_start(ctx, prof, 'start1')
    snap1 = snapshot(ctx, prof, 'start1')
    check_first_start(ctx, exp, start1, snap1, res, 'start 1')
    icons = prof / 'config/plugins' / (ctx.H + ':atmosphera-icons')
    current_icons = installed_payload(icons)
    # Bundled refresh is version-driven; changing bytes in the active revision
    # at the same version is not a shipped update and must not trigger replacement.
    old_icons = icons / '1.0.0'
    current_icons.rename(old_icons)
    old_manifest = json.loads((old_icons / 'manifest.json').read_bytes())
    old_manifest['version'] = old_icons.name
    write_json(old_icons / 'manifest.json', old_manifest)
    (old_icons / MARKER).write_text('previous bundled revision\n')
    old_tree = tree_of(old_icons)
    write_json(icons / '.versions.json', dict(active=old_icons.name, previous=None, activationId=1, bundled=old_icons.name))
    wall = installed_payload(prof / 'config/plugins' / (ctx.H + ':builtin-wallpapers')) / 'manifest.json'
    wall_mtime = wall.stat().st_mtime_ns
    start2 = cold_start(ctx, prof, 'start2')
    snapshot(ctx, prof, 'start2')
    check(res, 'start 2 ran the full %d s (exit 124)' % START_SECONDS, start2['rc'] == 124, 'exit %s' % start2['rc'])
    check(res, 'start 2 leaves no quickshell running', not start2['leftover'], start2['leftover'])
    m = ERRORS.search(start2['log'])
    check(res, 'start 2 log has no error signature', m is None, m.group(0) if m else '')
    serving = installed_payload(icons)
    check(res, 'start 2 serves exactly the shipped icons payload',
          serving == current_icons and tree_of(serving) == ctx.shipped_tree['atmosphera-icons'], serving)
    check(res, 'start 2 retains the previous icons revision byte-identically', tree_of(old_icons) == old_tree, old_icons)
    check(res, 'start 2 leaves the wallpapers manifest mtime unchanged',
          wall.is_file() and wall.stat().st_mtime_ns == wall_mtime, 'mtime changed')
    return res


def owned_files(root):
    """rel path -> (mode, content or link target) of everything under root, root included."""
    if not root.is_dir():
        return None
    return {p.relative_to(root).as_posix(): (oct(p.lstat().st_mode),
            os.readlink(p) if p.is_symlink() else p.read_bytes() if p.is_file() else None)
            for p in [root, *root.rglob('*')]}


def put_data(folder):
    data = folder / 'data'
    (data / 'sub dir').mkdir(parents=True)
    (data / 'sub dir' / "caf\u00e9 'one'.txt").write_text('kept\n')
    (data / 'sub dir').chmod(0o750)
    (data / 'secret').write_text('token\n')
    (data / 'secret').chmod(0o600)
    (data / 'latest').symlink_to('secret')
    # A payload file of the same name is not this one.
    (data / 'manifest.json').write_text('{"mine": true}\n')
    data.chmod(0o700)
    return owned_files(data)


def put_version_store(folder, active=True):
    """Give a flat plugin folder the layout of the install store."""
    version = json.loads((folder / 'manifest.json').read_bytes())['version']
    payload = folder.with_name('payload')
    folder.rename(payload)
    folder.mkdir()
    if active:
        (payload / 'Obsolete.qml').write_text('import QtQuick\nItem {}\n')
        payload.rename(folder / version)
    else:
        shutil.rmtree(payload)
    write_json(folder / '.versions.json', dict(active=version if active else None, previous=None, activationId=1))


def build_owned_data(ctx, prof):
    exp = build_settings_refs(ctx, prof)
    old = prof / 'config/plugins' / DEMO_OLD
    settings = (old / 'settings.json').read_bytes()
    (old / 'settings.json').unlink()
    put_version_store(old)
    (old / 'settings.json').write_bytes(settings)
    return exp, put_data(old), put_data(prof / 'config/plugins/builtin:atmosphera-icons')


def check_owned_data(ctx, prof, demo, icons, res, tag):
    plugins = prof / 'config/plugins'
    for name, want, extra in (('demo-custom-lockscreen', demo, {'settings.json'}), ('atmosphera-icons', icons, set())):
        folder = plugins / (ctx.H + ':' + name)
        got = owned_files(folder / 'data')
        check(res, '%s %s has its data, names and modes' % (tag, name), got == want, got)
        names = {p.name for p in folder.iterdir()}
        version = json.loads(ctx.shipped_manifest[name])['version']
        check(res, '%s %s has nothing else' % (tag, name), names == {version, '.versions.json', 'data'} | extra, names)
    left = sorted(p.name for p in plugins.iterdir() if p.name.startswith(('.flat-', '.migrat')))
    check(res, tag + ' leaves no working folder', not left, left)


def run_plugin_data(ctx, prof):
    """Fixture 16: what a plugin stored itself moves with its key, also when the move is repeated."""
    res = []
    exp, demo, icons = build_owned_data(ctx, prof)
    finish_start(ctx, prof, exp, res, 1)
    check_owned_data(ctx, prof, demo, icons, res, 'start 1')
    backup = next((prof / 'config/backups').glob('plugins-v5-*'))
    check(res, 'the backup has the data too', owned_files(backup / 'plugins' / DEMO_OLD / 'data') == demo, 'differs')
    (prof / 'config/plugins.json').write_bytes(exp['input_plugins'])
    shutil.rmtree(prof / 'config/backups')
    finish_start(ctx, prof, exp, res, 2)
    check_owned_data(ctx, prof, demo, icons, res, 'start 2')
    return res


def run_failed_data_copy(ctx, prof):
    """Fixture 17: the data can't be copied, so its folder stays where it is."""
    res = []
    exp, demo, icons = build_owned_data(ctx, prof)
    stand_ins = prof / 'bin'
    stand_ins.mkdir()
    (stand_ins / 'cp').write_text('#!/bin/sh\ncase "$*" in *demo-custom-lockscreen/data*.migrating-*) exit 1 ;; esac\n'
                                  'exec /usr/bin/cp "$@"\n')
    (stand_ins / 'cp').chmod(0o755)
    start1 = cold_start(ctx, prof, 'start1', programs=stand_ins)
    snap1 = snapshot(ctx, prof, 'start1')
    check(res, 'start 1 ran the full %d s (exit 124)' % START_SECONDS, start1['rc'] == 124, 'exit %s' % start1['rc'])
    check(res, 'start 1 reports the failed move', 'file moves failed' in start1['log'], 'not logged')
    check(res, 'start 1 leaves the migration pending', json.loads(snap1['small']['plugins.json'])['version'] == 4, 'finished')
    old = prof / 'config/plugins' / DEMO_OLD
    check(res, 'start 1 keeps the old folder and its data', owned_files(old / 'data') == demo, 'changed')
    check(res, 'start 1 made no new folder', not (old.parent / (ctx.H + ':demo-custom-lockscreen')).exists(), 'there')
    shutil.rmtree(prof / 'config/backups')
    exp['input_plugins'] = (prof / 'config/plugins.json').read_bytes()
    finish_start(ctx, prof, exp, res, 2)
    check_owned_data(ctx, prof, demo, icons, res, 'start 2')
    return res


def run_uninstalled(ctx, prof):
    """Fixture 18: both plugins are marked as uninstalled. One has no folder and gets a new one; the other
    was really uninstalled and stays so."""
    res = []
    build_settings_refs(ctx, prof)
    plugins = prof / 'config/plugins'
    icons_old, icons_new = 'builtin:atmosphera-icons', ctx.H + ':atmosphera-icons'
    shutil.rmtree(plugins / DEMO_OLD)
    put_version_store(plugins / icons_old, active=False)
    profile = json.loads((prof / 'config/plugins.json').read_bytes())
    for key in (DEMO_OLD, icons_old):
        profile['states'][key]['uninstalled'] = True
    write_json(prof / 'config/plugins.json', profile)
    start1 = cold_start(ctx, prof, 'start1')
    snap1 = snapshot(ctx, prof, 'start1')
    check(res, 'start 1 ran the full %d s (exit 124)' % START_SECONDS, start1['rc'] == 124, 'exit %s' % start1['rc'])
    saved = json.loads(snap1['small']['plugins.json'])
    demo_new = ctx.H + ':demo-custom-lockscreen'
    check(res, 'start 1 finished the migration', saved['version'] == ctx.version and pending_keys(ctx, prof) is None, saved)
    check(res, 'the recreated plugin is installed', saved['states'][demo_new] == {'enabled': True, 'sourceUrl': ctx.B}
          and tree_of(installed_payload(plugins / demo_new)) == ctx.shipped_tree['demo-custom-lockscreen'], saved['states'])
    check(res, 'the removed plugin stays removed', saved['states'][icons_new].get('uninstalled') is True
          and [p.name for p in (plugins / icons_new).iterdir()] == ['.versions.json']
          and not (plugins / icons_old).exists(), saved['states'])
    bar = json.loads(snap1['small']['settings/bar.json'])
    check(res, 'the recreated plugin keeps its placement', bar['widgets']['left'][0]['id'] == 'plugin:' + demo_new, bar['widgets'])
    check(res, 'the lock screen follows it', json.loads(snap1['small']['settings/general.json'])['lockScreenPlugin'] == demo_new,
          'old key')
    check(res, 'the placement of the removed plugin is left alone',
          bar['screenOverrides'][0]['widgets']['left'] == [{'id': 'plugin:' + icons_old}], bar['screenOverrides'])
    return res


def run_killed_before_registry(ctx, prof):
    """Fixture 19: killed after the settings are saved, before plugins.json has its new version. An older shell
    at another path then moves the plugins on, and what they own has to follow."""
    res = []
    _exp, demo_data, icons_data = build_owned_data(ctx, prof)
    # The wallpaper step is the first program after the references are saved.
    killed_start(ctx, prof, 'python3', '*migrate-wallpapers*', res)
    check(res, 'start 1 saved the references', b'builtin:' not in (prof / 'config/settings/bar.json').read_bytes(), 'old keys')
    check(res, 'start 1 did not finish plugins.json',
          json.loads((prof / 'config/plugins.json').read_bytes())['version'] == 4, 'finished')
    elsewhere, moved = shell_elsewhere(ctx)
    states = older_registry_start(ctx, prof, elsewhere, res)['states']
    check(res, 'the older shell moved the plugins on', moved + ':atmosphera-icons' in states, sorted(states))
    start3 = cold_start(ctx, prof, 'start3')
    snap3 = snapshot(ctx, prof, 'start3')
    check(res, 'start 3 ran the full %d s (exit 124)' % START_SECONDS, start3['rc'] == 124, 'exit %s' % start3['rc'])
    small = {name: json.loads(snap3['small'][name]) for name in
             ('plugins.json', 'settings/bar.json', 'settings/controlCenter.json', 'settings/desktopWidgets.json', 'settings/general.json')}
    demo, icons = moved + ':demo-custom-lockscreen', moved + ':atmosphera-icons'
    states = small['plugins.json']['states']
    check(res, 'both plugins are enabled where they are', states[demo]['enabled'] and states[icons]['enabled'], states)
    named = [small['settings/bar.json']['widgets']['left'][0]['id'],
             small['settings/bar.json']['screenOverrides'][0]['widgets']['left'][0]['id'],
             small['settings/controlCenter.json']['shortcuts']['left'][0]['id'],
             small['settings/desktopWidgets.json']['monitorWidgets'][0]['widgets'][0]['id'],
             'plugin:' + small['settings/general.json']['lockScreenPlugin']]
    for key, want in ((demo, demo_data), (icons, icons_data)):
        got = owned_files(prof / 'config/plugins' / key / 'data')
        check(res, '%s has the data this shell had moved' % key, got == want, got)
    for suffix, want in (('.json', SETTINGS_FILE_BYTES), ('.config.json', CONFIG_FILE_BYTES)):
        path = prof / 'config/settings/plugins' / (demo + suffix)
        check(res, 'its settings file %s follows' % suffix, path.is_file() and path.read_bytes() == want, 'missing or changed')
    check(res, 'every placement leads there', named == ['plugin:' + key for key in (demo, icons, demo, demo, demo)], named)
    check(res, 'start 3 owes no references', pending_keys(ctx, prof) is None, pending_keys(ctx, prof))
    return res


def run_killed_then_older_here(ctx, prof):
    """Fixture 26: killed like fixture 19, but the older shell runs from the same path. It must not take the
    plugins for new ones and build their folders again."""
    res = []
    exp, demo, icons = build_owned_data(ctx, prof)
    killed_start(ctx, prof, 'python3', '*migrate-wallpapers*', res)
    older_registry_start(ctx, prof, ctx.shell, res)
    check_owned_data(ctx, prof, demo, icons, res, 'start 2')
    exp.update(log_has=common_log(ctx), backup=False)
    finish_start(ctx, prof, exp, res, 3)
    check_owned_data(ctx, prof, demo, icons, res, 'start 3')
    return res


def run_unwritable_registry(ctx, prof):
    """Fixture 20: plugins.json can't be written, so the key map has to outlive the start."""
    res = []
    exp = build_settings_refs(ctx, prof)
    settings = {p: p.read_bytes() for p in (prof / 'config/settings').glob('*.json')}
    path = prof / 'config/plugins.json'
    blocked = prof / 'blocked'
    blocked.mkdir()
    path.rename(blocked / 'plugins.json')
    path.symlink_to(blocked / 'plugins.json')
    blocked.chmod(0o555)
    try:
        start1 = cold_start(ctx, prof, 'start1')
        snapshot(ctx, prof, 'start1')
    finally:
        blocked.chmod(0o755)
    check(res, 'start 1 ran the full %d s (exit 124)' % START_SECONDS, start1['rc'] == 124, 'exit %s' % start1['rc'])
    check(res, 'start 1 could not save plugins.json', path.read_bytes() == exp['input_plugins'], 'the fault did not hold')
    changed = [p.name for p, data in settings.items() if b'builtin:' in data and b'builtin:' not in p.read_bytes()]
    check(res, 'start 1 leaves the references', not changed, changed)
    check(res, 'start 1 loads the plugins', common_log(ctx)[0] in start1['log'], 'not loaded')
    check(res, 'start 1 reports it', 'saving plugins.json failed' in start1['log'], 'not logged')
    check(res, 'start 1 keeps the old-to-new keys', pending_keys(ctx, prof) == moved_keys(ctx), pending_keys(ctx, prof))
    path.unlink()
    (blocked / 'plugins.json').rename(path)
    shutil.rmtree(prof / 'config/backups')
    finish_start(ctx, prof, exp, res, 2)
    return res


def older_shell_took_data(ctx, prof, res):
    """Starts 1 and 2: this shell moves the plugins with their data but can't finish; an older shell at another
    path moves them again and keeps the data only in its backup."""
    exp, demo, icons = build_owned_data(ctx, prof)
    block_bar_save(ctx, prof, exp, res)
    elsewhere, moved = shell_elsewhere(ctx)
    older_registry_start(ctx, prof, elsewhere, res)
    plugins = prof / 'config/plugins'
    folders = plugins / (moved + ':demo-custom-lockscreen'), plugins / (moved + ':atmosphera-icons')
    for folder in folders:
        check(res, 'the older shell left the data of %s behind' % folder.name,
              set(owned_files(folder / 'data') or {}) <= {'.'}, 'still there')
    backups = list((prof / 'config/backups').glob('plugins-v5-*/plugins/%s:demo-custom-lockscreen' % ctx.H))
    check(res, 'only the backup of the older shell has it',
          len(backups) == 1 and owned_files(backups[0] / 'data') == demo, backups)
    return (*folders, demo, icons, backups[0].parents[1])


def run_data_after_older_shell(ctx, prof):
    """Fixture 21: this shell brings the data back from that backup, but not over data that is there."""
    res = []
    demo, icons, demo_data, _icons_data, _backup = older_shell_took_data(ctx, prof, res)
    (icons / 'data').mkdir(exist_ok=True)
    (icons / 'data/new').write_text('written since\n')
    icons_now = owned_files(icons / 'data')
    backups = owned_files(prof / 'config/backups')
    start3 = cold_start(ctx, prof, 'start3')
    snapshot(ctx, prof, 'start3')
    check(res, 'start 3 ran the full %d s (exit 124)' % START_SECONDS, start3['rc'] == 124, 'exit %s' % start3['rc'])
    got = owned_files(demo / 'data')
    check(res, 'start 3 restores the data, names and modes', got == demo_data, got)
    check(res, 'start 3 reports it', 'restored the data of ' + demo.name in start3['log'], 'not logged')
    check(res, 'start 3 leaves newer data alone', owned_files(icons / 'data') == icons_now, owned_files(icons / 'data'))
    check(res, 'start 3 changes no backup', owned_files(prof / 'config/backups') == backups, 'changed')
    check(res, 'start 3 leaves no working folder', not (demo / '.restored').exists(), 'there')
    check(res, 'start 3 owes no references', pending_keys(ctx, prof) is None, pending_keys(ctx, prof))
    return res


def run_unclear_data_backup(ctx, prof):
    """Fixture 22: two backups could hold the data, so none is used and the log says where they are."""
    res = []
    demo, icons, _demo_data, _icons_data, backup = older_shell_took_data(ctx, prof, res)
    shutil.copytree(backup, backup.with_name('plugins-v5-20990101-000000'), symlinks=True)
    backups = owned_files(prof / 'config/backups')
    start3 = cold_start(ctx, prof, 'start3')
    snapshot(ctx, prof, 'start3')
    check(res, 'start 3 ran the full %d s (exit 124)' % START_SECONDS, start3['rc'] == 124, 'exit %s' % start3['rc'])
    for folder in (demo, icons):
        check(res, 'start 3 guesses no data for ' + folder.name, set(owned_files(folder / 'data') or {}) <= {'.'}, 'restored')
        check(res, 'start 3 says where to look for that of ' + folder.name,
              'the data of %s was not restored; look for %s:' % (folder.name, ctx.H) in start3['log'], 'not logged')
    check(res, 'start 3 changes no backup', owned_files(prof / 'config/backups') == backups, 'changed')
    check(res, 'start 3 owes no references', pending_keys(ctx, prof) is None, pending_keys(ctx, prof))
    return res


def failing_restore_programs(prof):
    """A cp that breaks off half-way while plugin data is brought back."""
    stand_ins = prof / 'bin'
    stand_ins.mkdir()
    (stand_ins / 'cp').write_text('#!/bin/sh\ncase "$*" in *.restored) ;; *) exec /usr/bin/cp "$@" ;; esac\n'
                                  'for last; do :; done\nmkdir -p "$last/part"; echo half > "$last/part/secret"\n'
                                  'chmod 500 "$last/part"; echo "cp: No space left on device" >&2; exit 1\n')
    (stand_ins / 'cp').chmod(0o755)
    return stand_ins


def run_failed_restore(ctx, prof):
    """Fixture 23: the copy from the backup fails half-way. The placements are right all the same, and the next
    start only has the data left to do."""
    res = []
    demo, icons, demo_data, icons_data, _backup = older_shell_took_data(ctx, prof, res)
    start3 = cold_start(ctx, prof, 'start3', programs=failing_restore_programs(prof))
    snap3 = snapshot(ctx, prof, 'start3')
    check(res, 'start 3 ran the full %d s (exit 124)' % START_SECONDS, start3['rc'] == 124, 'exit %s' % start3['rc'])
    left = json.loads(snap3['small']['settings/bar.json'])['widgets']['left'][0]['id']
    check(res, 'start 3 rewrites the placements', left == 'plugin:' + demo.name, left)
    check(res, 'start 3 finishes the profile', json.loads(snap3['small']['plugins.json'])['version'] == ctx.version, 'pending')
    check(res, 'start 3 keeps the old-to-new keys', pending_keys(ctx, prof) == moved_keys(ctx), pending_keys(ctx, prof))
    for folder in (demo, icons):
        check(res, 'start 3 leaves no part of the copy in ' + folder.name, not (folder / '.restored').exists()
              and set(owned_files(folder / 'data') or {}) <= {'.'}, sorted(p.name for p in folder.iterdir()))
        check(res, 'start 3 reports ' + folder.name, 'could not copy the data of ' + folder.name in start3['log'], 'not logged')
    start4 = cold_start(ctx, prof, 'start4')
    snap4 = snapshot(ctx, prof, 'start4')
    check(res, 'start 4 ran the full %d s (exit 124)' % START_SECONDS, start4['rc'] == 124, 'exit %s' % start4['rc'])
    for folder, want in ((demo, demo_data), (icons, icons_data)):
        got = owned_files(folder / 'data')
        check(res, 'start 4 restores the data of ' + folder.name, got == want, got)
    check(res, 'start 4 changes no other file', snap4['small'] == snap3['small'], 'changed')
    check(res, 'start 4 rewrites no placement', 'rewrote placement references' not in start4['log'], 'rewritten')
    check(res, 'start 4 owes nothing', pending_keys(ctx, prof) is None, pending_keys(ctx, prof))
    return res


def run_unreadable_backup(ctx, prof):
    """Fixture 24: a second backup can't be looked into, on any level, so the readable one proves nothing."""
    res = []
    demo, _icons, _demo_data, _icons_data, backup = older_shell_took_data(ctx, prof, res)
    inside = 'plugins/%s:demo-custom-lockscreen' % ctx.H
    for number, level in enumerate(('.', 'plugins', inside, inside + '/data'), 3):
        own = prof.with_name('%s-%d' % (prof.name, number))
        shutil.copytree(prof, own, symlinks=True)
        other = own / 'config/backups/plugins-v5-20990101-000000'
        shutil.copytree(backup, other, symlinks=True)
        closed = other / level
        mode = closed.stat().st_mode
        closed.chmod(0)
        start = cold_start(ctx, own, 'start%d' % number)
        closed.chmod(mode)
        check(res, 'start %d ran the full %d s (exit 124)' % (number, START_SECONDS), start['rc'] == 124, 'exit %s' % start['rc'])
        data = owned_files(own / 'config/plugins' / demo.name / 'data')
        check(res, 'no data is guessed while %s is closed' % level, set(data or {}) <= {'.'}, 'restored')
        check(res, 'the log says where to look while %s is closed' % level,
              'the data of %s was not restored; look for %s:' % (demo.name, ctx.H) in start['log'], 'not logged')
        check(res, 'nothing is owed while %s is closed' % level, pending_keys(ctx, own) is None, pending_keys(ctx, own))
    return res


def run_reinstalled(ctx, prof):
    """Fixture 25: one of two failed restores belongs to a plugin that is then uninstalled and installed again.
    Its old data stays away; the other plugin still gets its own."""
    res = []
    demo, icons, _demo_data, icons_data, _backup = older_shell_took_data(ctx, prof, res)
    start3 = cold_start(ctx, prof, 'start3', programs=failing_restore_programs(prof), reinstall=demo.name)
    snapshot(ctx, prof, 'start3')
    check(res, 'start 3 could not restore either', all('could not copy the data of ' + folder.name in start3['log']
                                                      for folder in (demo, icons)), 'not logged')
    check(res, 'start 3 uninstalled and installed one again', 'PROFILE_REINSTALLED: true,true' in start3['log'], 'not logged')
    still = {'builtin:atmosphera-icons': ctx.H + ':atmosphera-icons'}
    check(res, 'start 3 keeps the key of the other one', pending_keys(ctx, prof) == still, pending_keys(ctx, prof))
    start4 = cold_start(ctx, prof, 'start4')
    snapshot(ctx, prof, 'start4')
    check(res, 'start 4 ran the full %d s (exit 124)' % START_SECONDS, start4['rc'] == 124, 'exit %s' % start4['rc'])
    check(res, 'start 4 leaves the new install empty', set(owned_files(demo / 'data') or {}) <= {'.'}, 'old data is back')
    check(res, 'start 4 restores the other one', owned_files(icons / 'data') == icons_data, owned_files(icons / 'data'))
    check(res, 'start 4 owes nothing', pending_keys(ctx, prof) is None, pending_keys(ctx, prof))
    return res


CUSTOM_RUNS = {
    '6-content-refresh': run_fresh_content_refresh,
    '7-unsaved-references': run_unsaved_references,
    '8-unsaved-registry': run_unsaved_registry,
    '9-downgrade': run_downgrade,
    '10-downgrade-elsewhere': run_downgrade_elsewhere,
    '11-killed-after-keys': run_killed_after_keys,
    '12-killed-before-removal': run_killed_before_removal,
    '13-unwritable-keys': run_unwritable_keys,
    '14-unusable-keys': run_unusable_keys,
    '15-gone-plugin': run_gone_plugin,
    '16-plugin-data': run_plugin_data,
    '17-failed-data-copy': run_failed_data_copy,
    '18-uninstalled': run_uninstalled,
    '19-killed-before-registry': run_killed_before_registry,
    '20-unwritable-registry': run_unwritable_registry,
    '21-data-after-older-shell': run_data_after_older_shell,
    '22-unclear-data-backup': run_unclear_data_backup,
    '23-failed-restore': run_failed_restore,
    '24-unreadable-backup': run_unreadable_backup,
    '25-reinstalled': run_reinstalled,
    '26-killed-then-older-here': run_killed_then_older_here,
}


def build_fixtures():
    return [
        ('1-user-shaped-v4', build_user_shaped),
        ('2-pre06-hashes', build_pre06_hashes),
        ('3-duplicate', build_duplicate),
        ('4-settings-references', build_settings_refs),
        ('5-fresh', build_fresh),
    ] + [(name, None) for name in CUSTOM_RUNS]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--source', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--release', type=Path, required=True)
    ap.add_argument('--older-registry', type=Path, required=True,
                    help='Services/Plugins/Registry.qml of e440de9a5, which knows no key map file')
    ap.add_argument('--start-seconds', type=int, default=START_SECONDS, help='how long each start runs; more on a busy guest')
    profile_argument(ap)
    a = ap.parse_args()
    globals()['START_SECONDS'] = a.start_seconds
    guest = activate_profile(a.guest_profile)
    guest.prepare_roots()
    source = a.source.resolve()
    output = a.output.resolve()
    release = a.release.resolve()
    if not all(path.is_relative_to(guest.workspace) for path in (source, output, release)):
        raise SetupError('source, output and release must stay inside the assigned VM workspace')
    if not (source / 'shell.qml').is_file() or output.is_relative_to(source):
        raise SetupError('source must be a shell tree and output must be separate')
    if (release / 'VERSION').read_text().strip() != '0.14.0':
        raise SetupError('expected the v0.14.0 release fixture')
    older_registry = a.older_registry.read_bytes()
    if KEYS_FILE.encode() in older_registry or b'readonly property int currentVersion: 7' not in older_registry:
        raise SetupError('expected a version 7 registry from before the key map file')
    runtime = guest.work_base / ('plugin-profile-' + output.name)
    if output.exists() or runtime.exists():
        raise SetupError('output or runtime for %s already exists' % output.name)
    if short_hash('https://github.com/alexindigo/atmosphera-plugins') != REGISTRY_HASH:
        raise SetupError('hash helper does not reproduce the registry key hash')
    output.mkdir(parents=True)
    runtime.mkdir(parents=True)
    before = tree_of(source)
    shell = runtime / 'shell'
    shutil.copytree(source, shell, symlinks=True, ignore=shutil.ignore_patterns('.git', '.a-tmp', '.envrc'))
    owner = probe_owner_path(shell)
    owner.write_text(inject_probe(owner.read_text(), CATALOG_PROBE))
    ctx = Ctx(shell.resolve(), runtime, output, guest, release, older_registry)
    results = {}
    for name, build in build_fixtures():
        res = []
        try:
            if name in CUSTOM_RUNS:
                setup_profile(ctx, name)
                res = CUSTOM_RUNS[name](ctx, ctx.runtime_profile)
            else:
                setup_profile(ctx, name)
                res = run_layout_fixture(ctx, name, build)
        except SetupError:
            raise
        except Exception:
            check(res, 'fixture raised an exception', False, traceback.format_exc()[-800:])
        passed = all(c['ok'] for c in res)
        results[name] = {'pass': passed, 'checks': res}
        print('%s: %s' % (name, 'PASS' if passed else 'FAIL'), flush=True)
        for c in res:
            if not c['ok']:
                print('   FAIL %s: %s' % (c['name'], c['detail']), flush=True)
    source_unchanged = tree_of(source) == before
    everything = source_unchanged and all(r['pass'] for r in results.values())
    receipt = {'source': str(source), 'shell_dir': ctx.shell_dir, 'h': ctx.H, 'ho': ctx.HO,
               'currentVersion': ctx.version, 'source_unchanged': source_unchanged,
               'fixtures': results, 'pass': everything}
    write_json(output / 'result.json', receipt)
    print(json.dumps({k: v['pass'] for k, v in results.items()}), 'source_unchanged', source_unchanged, flush=True)
    return 0 if everything else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except SetupError as e:
        print('SETUP ERROR: %s' % e, file=sys.stderr)
        sys.exit(2)
