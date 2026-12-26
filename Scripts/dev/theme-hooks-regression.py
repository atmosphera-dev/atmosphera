#!/usr/bin/env python3
"""Every theme hook of the registry, with its app's config present and the app not running.

A failed hook warns the user and runs again at the next theme change, so an app
that isn't running must not fail one. For a test guest only: needs qs, dbus-run-session,
procps and a disk-backed TMPDIR. The apps' own commands are stand-ins that behave like the
real ones do when their app is stopped; HOME is private.
"""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
from tempfile import TemporaryDirectory
import tomllib
import unittest

from workspace_guard import require_disk_backed_paths


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('theme_ownership', ROOT / 'Scripts/dev/theme-ownership-regression.py')
theme_ownership = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(theme_ownership)

DUMP = '''
import QtQuick
import Quickshell
import qs.Commons
import qs.Services.System
import qs.Services.Theming

ShellRoot {
  Component.onCompleted: Qt.callLater(() => {
    ProgramCheckerService.availableEmacsClients = [{ name: "modern", path: "~/.config/emacs" }];
    const all = TemplateRegistry.terminals.concat(TemplateRegistry.applications);
    Settings.data.templates.activeTemplates = all.map(app => ({ id: app.id, enabled: true }));
    console.log("HOOKS:" + JSON.stringify({ hooked: all.filter(app => app.postHook || app.postProcess).map(app => app.id),
                                            config: TemplateProcessor.buildPredefinedTemplateConfig("dark") }));
    Qt.quit();
  })
}
'''

# The user's own config of each app with a hook, below HOME. A new hook needs a row.
CONFIGS = {
    'foot': {'.config/foot/foot.ini': '[main]\n'},
    'ghostty': {'.config/ghostty/config': 'font-size = 12\n'},
    'kitty': {'.config/kitty/kitty.conf': 'include ./current-theme.conf\n'},
    'alacritty': {'.config/alacritty/alacritty.toml': '[font]\nsize = 12\n'},
    'wezterm': {'.config/wezterm/wezterm.lua': 'local config = {}\nreturn config\n'},
    'starship': {'.config/starship.toml': 'add_newline = false\n'},
    'gtk': {'.config/gtk-3.0/gtk.css': '* {}\n', '.config/gtk-4.0/gtk.css': '* {}\n'},
    'kcolorscheme': {'.config/kdeglobals': '[General]\nfont=x\n'},
    'fuzzel': {'.config/fuzzel/fuzzel.ini': 'font=x\n'},
    'vicinae': {'.config/vicinae/settings.json': '{}\n'},
    'walker': {'.config/walker/config.toml': 'theme = "default"\n'},
    'pywalfox': {},
    'spicetify': {'.config/spicetify/config-xpui.ini': '[Setting]\ncurrent_theme = Comfy\n'},
    'zenBrowser': {'.zen/me.default/chrome/userChrome.css': '* {}\n'},
    'cava': {'.config/cava/config': '[color]\nforeground = 1\n'},
    'yazi': {'.config/yazi/theme.toml': '[mgr]\n'},
    'emacs': {'.config/emacs/init.el': ''},
    'labwc': {'.config/labwc/rc.xml': '<labwc_config/>\n'},
    'niri': {'.config/niri/config.kdl': 'input {}\n'},
    'sway': {'.config/sway/config': 'gaps inner 1\n'},
    'scroll': {'.config/scroll/config': 'gaps inner 1\n'},
    'hyprland': {'.config/hypr/hyprland.conf': 'general {}\n'},
    'mango': {'.config/mango/config.conf': 'gappih=1\n'},
    'btop': {'.config/btop/btop.conf': 'color_theme = "Default"\n'},
    'zathura': {'.config/zathura/zathurarc': 'include noctaliarc\n'},
    'nano': {'.config/nano/nanorc': 'set linenumbers\n'},
}

# What the real commands do while their app is stopped.
STOPPED = {
    'labwc': 'exit 1',  # labwc 0.20.3: "LABWC_PID not set"
    'hyprctl': 'exit 1',  # Hyprland 0.57.2: "HYPRLAND_INSTANCE_SIGNATURE not set!"
    'swaymsg': 'exit 1',  # sway 1.12: "Unable to retrieve socket path"
    'scrollmsg': 'exit 1',  # a fork of swaymsg
    'mmsg': 'exit 1',  # mangowc, from its source: "MANGO_INSTANCE_SIGNATURE is not set"
    'emacsclient': 'exit 1',  # Emacs 31.1: "can't find socket"
    'vicinae': 'exit 1',  # vicinae 0.31.2: "Failed to connect to .../vicinae.sock", ping as well
    'kitty': '[ "$2" != themes ]',  # kitty 0.51.1: "+kitten themes" fails offline, "+runpy" does not
    'pywalfox': 'exit 0',  # pywalfox 2.9.0 only skips a missing socket
    'spicetify': 'exit 0',  # spicetify 2.46.7, from its source: it patches Spotify's files
}


class Hooks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        require_disk_backed_paths(os.environ.get('TMPDIR', ''))
        temporary = TemporaryDirectory(dir=os.environ['TMPDIR'])
        cls.addClassCleanup(temporary.cleanup)
        cls.base = Path(temporary.name).resolve()
        shell = theme_ownership.create_shell(cls.base / 'shell')
        shell.write_text(DUMP)
        shutil.copy2(ROOT / 'Assets/noctalia.svg', shell.parent / 'Assets')
        # The system's commands without those of the apps, which would reach the real ones.
        cls.system = cls.base / 'system'
        cls.system.mkdir()
        for folder in reversed(os.environ['PATH'].split(':')):
            for path in Path(folder).glob('*'):
                if path.name not in STOPPED and path.name != 'Hyprland':
                    (cls.system / path.name).unlink(missing_ok=True)
                    (cls.system / path.name).symlink_to(path)
        (cls.base / 'dump').mkdir(mode=0o700)
        env = dict(cls.environment(cls.base / 'HOME', cls.base / 'none'), QT_QPA_PLATFORM='offscreen',
                   XDG_RUNTIME_DIR=str(cls.base / 'dump'), QML_IMPORT_PATH=str(shell.parent / 'imports'))
        run = subprocess.run(['qs', '-p', str(shell), '--no-color'], env=env, capture_output=True, text=True, timeout=60)
        lines = [line for line in (run.stdout + run.stderr).splitlines() if 'HOOKS:' in line]
        if len(lines) != 1:
            raise AssertionError(f'the registry was not read\n{run.stdout}{run.stderr}')
        registry = json.loads(lines[0].split('HOOKS:', 1)[1])
        cls.hooked, cls.config = registry['hooked'], registry['config']

    @classmethod
    def environment(cls, home, commands):
        env = {name: value for name, value in os.environ.items()
               if name not in ('SWAYSOCK', 'SCROLLSOCK', 'LABWC_PID', 'HYPRLAND_INSTANCE_SIGNATURE', 'HYPRLAND_CONFIG',
                               'STARSHIP_CONFIG', 'ALTERNATE_EDITOR', 'ATMOSPHERA_CONFIG_DIR')}
        return dict(env, HOME=str(home), XDG_CONFIG_HOME=str(home / '.config'), XDG_CACHE_HOME=str(home / '.cache'),
                    XDG_DATA_HOME=str(home / '.local/share'), XDG_RUNTIME_DIR=str(home / 'run'),
                    PATH=f'{commands}:{cls.system}', PYTHONDONTWRITEBYTECODE='1')

    def setUp(self):
        temporary = TemporaryDirectory(dir=self.base)
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        self.home, self.commands = folder / 'home', folder / 'commands'
        (self.home / 'run').mkdir(parents=True, mode=0o700)
        self.commands.mkdir()
        for name, script in STOPPED.items():
            self.command(name, script)
        for files in CONFIGS.values():
            for name, text in files.items():
                (self.home / name).parent.mkdir(parents=True, exist_ok=True)
                (self.home / name).write_text(text)
        # All outputs without their hooks, for the hooks to find.
        text = self.config.replace(str(self.base / 'HOME'), str(self.home))
        self.hooks = {}
        for name, template in tomllib.loads(text)['templates'].items():
            if 'post_hook' in template:
                self.hooks.setdefault(next((app for app in self.hooked if name == app or name.startswith(app + '_')), name),
                                      template['post_hook'])
        config = folder / 'outputs.toml'
        config.write_text(''.join(line for line in text.splitlines(True) if not line.startswith('post_hook')))
        subprocess.run(['python3', str(ROOT / 'Scripts/python/src/theming/template-processor.py'), '--scheme',
                        str(ROOT / 'Assets/ColorScheme/MacOS/MacOS.json'), '--config', str(config)],
                       env=self.environment(self.home, self.commands), check=True, timeout=60)

    def command(self, name, script):
        path = self.commands / name
        path.unlink(missing_ok=True)
        path.write_text(f'#!/bin/bash\n{script}\n')
        path.chmod(0o755)

    def run_hook(self, app, bus=True, **variables):
        env = dict(self.environment(self.home, self.commands), **variables)
        if not bus:
            env['DBUS_SESSION_BUS_ADDRESS'] = f'unix:path={self.home}/no-bus'
        run = subprocess.run([*(['dbus-run-session', '--'] if bus else []), 'sh', '-c', self.hooks[app]],
                             env=env, cwd=self.base, capture_output=True, text=True, timeout=60)
        self.output = run.stdout + run.stderr
        return run.returncode

    def test_every_hook_has_a_row(self):
        self.assertEqual(set(self.hooked), set(CONFIGS))
        self.assertEqual(set(self.hooks), set(CONFIGS))

    def test_a_stopped_app_is_no_failure(self):
        for bus in (True, False):
            for app in self.hooks:
                with self.subTest(app=app, bus=bus):
                    self.assertEqual(self.run_hook(app, bus), 0, self.output)

    def test_kde_through_the_python_library(self):
        module = self.home / 'python/jeepney'
        (module / 'io').mkdir(parents=True)
        (module / '__init__.py').write_text('DBusAddress = lambda *a, **k: None\nnew_signal = lambda *a: None\n')
        (module / 'io/__init__.py').write_text('')
        missing, failed = 'KeyError("DBUS_SESSION_BUS_ADDRESS")', 'ConnectionResetError(104, "reset")'
        for opening, sending, code in ((missing, None, 0), ('FileNotFoundError(2, "No such file")', None, 0),
                                       (None, None, 0), (None, failed, 1)):
            with self.subTest(opening=opening, sending=sending):
                (module / 'io/blocking.py').write_text(
                    'class Bus:\n    __enter__ = lambda self: self\n    __exit__ = lambda *a: None\n'
                    f'    def send(self, message):\n        {f"raise {sending}" if sending else "pass"}\n'
                    f'def open_dbus_connection(bus):\n    {f"raise {opening}" if opening else "return Bus()"}\n')
                self.assertEqual(self.run_hook('kcolorscheme', PYTHONPATH=str(module.parent)), code, self.output)
                self.assertIn('Name', (self.home / '.config/kdeglobals').read_text())

    def test_a_missing_command_is_a_failure(self):
        for app, name in (('labwc', 'labwc'), ('hyprland', 'hyprctl'), ('sway', 'swaymsg'), ('scroll', 'scrollmsg'),
                          ('mango', 'mmsg'), ('emacs', 'emacsclient'), ('vicinae', 'vicinae'), ('pywalfox', 'pywalfox'),
                          ('spicetify', 'spicetify')):
            with self.subTest(app=app):
                (self.commands / name).unlink()
                self.assertEqual(self.run_hook(app), 127, self.output)

    def test_a_running_app_that_refuses_is_a_failure(self):
        self.command('vicinae', '[ "$1" = ping ]')
        self.command('emacsclient', '[ "$2" = t ]')
        self.command('spicetify', 'exit 1')
        for app in ('vicinae', 'emacs', 'spicetify'):
            with self.subTest(app=app):
                self.assertEqual(self.run_hook(app), 1, self.output)

    def test_a_config_that_cannot_be_written_is_a_failure(self):
        for app, name in (('cava', '.config/cava/config'), ('btop', '.config/btop/btop.conf'),
                          ('sway', '.config/sway/config'), ('ghostty', '.config/ghostty/config'),
                          ('kcolorscheme', '.config/kdeglobals'), ('foot', '.config/foot/foot.ini')):
            with self.subTest(app=app):
                path = self.home / name
                path.chmod(0o444)
                path.parent.chmod(0o555)
                try:
                    self.assertNotEqual(self.run_hook(app), 0, self.output)
                finally:
                    path.parent.chmod(0o755)

    def test_kitty_needs_the_include_or_the_command_that_adds_it(self):
        (self.home / '.config/kitty/kitty.conf').write_text('font_size 12\n')
        self.assertNotEqual(self.run_hook('kitty'), 0, self.output)
        self.command('kitty', 'exit 0')
        self.assertEqual(self.run_hook('kitty'), 0, self.output)

    def test_a_running_app_is_told(self):
        """A process with the app's name ends by the signal that makes the app reload."""
        for app, number, arguments, told in (('cava', signal.SIGUSR1, (), True), ('btop', signal.SIGUSR2, (), True),
                                             ('cava', signal.SIGUSR1, ('-p', '/dev/stdin'), False)):
            with self.subTest(app=app, arguments=arguments):
                shutil.copy2(shutil.which('bash'), self.commands / app)
                process = subprocess.Popen([str(self.commands / app), '-c', 'echo up; read line; exit 0', app, *arguments],
                                           stdin=subprocess.PIPE, stdout=subprocess.PIPE)
                with process:
                    process.stdout.readline()
                    self.assertEqual(self.run_hook(app), 0, self.output)
                    process.stdin.close()
                    self.assertEqual(process.wait(timeout=30), -number if told else 0)


if __name__ == '__main__':
    unittest.main()
