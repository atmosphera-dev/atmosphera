#!/usr/bin/env python3
"""Run the real theming services against a controlled sampler and generator.

For a test guest only: needs qs, and TMPDIR on disk. The shell under test uses a
private HOME and profile. The generator is the production script behind a small
wrapper that can hold it, so a case decides the order of events.
"""

import base64
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from workspace_guard import require_disk_backed_paths


ROOT = Path(__file__).resolve().parents[2]

STUBS = {
    'Commons/Settings.qml': '''
import QtQuick
import Quickshell
Singleton {
  readonly property string configDir: Quickshell.shellDir + "/profile/"
  readonly property string cacheDir: Quickshell.shellDir + "/cache/"
  function getDefaultValue(path) { return undefined; }
  property QtObject data: QtObject {
    property QtObject colorSchemes: QtObject {
      property bool darkMode: true
      property bool useWallpaperColors: true
      property bool syncGsettings: false
      property string predefinedScheme: ""
      property string generationMethod: "tonal-spot"
      property string monitorForColors: "TEST"
    }
    property QtObject templates: QtObject {
      property var activeTemplates: []
      property bool enableUserTheming: false
    }
    property QtObject hooks: QtObject {
      property bool enabled: true
      property var listeners: ({ wallpaperChange: "timeout 20 sh -c 'echo ran > \\"$THEME_PIPES/hook\\"'" })
    }
  }
}
''',
    'Commons/Logger.qml': '''
import Quickshell
Singleton {
  function i(...text) { console.log(text.join(" ")); }
  function d(...text) { console.log(text.join(" ")); }
  function w(...text) { console.warn(text.join(" ")); }
  function e(...text) { console.error(text.join(" ")); }
}
''',
    'Commons/I18n.qml': '''
import Quickshell
Singleton {
  function tr(key) { return key; }
}
''',
    'Services/UI/ToastService.qml': '''
import Quickshell
Singleton {
  function showNotice(...request) {}
  property var warnings: []
  function showWarning(...request) { warnings = warnings.concat([request]); }
  function showWarningRequest(request) { warnings = warnings.concat([request]); }
  function showError(...request) {}
}
''',
    'Services/UI/WallpaperService.qml': '''
import Quickshell
Singleton {
  signal wallpaperChanged(string screenName, string path)
  signal colorWallpaperChanged(string screenName)
  property bool perWorkspace: false
  function getColorWallpaper(monitor) { return "/fixture.png"; }
}
''',
    'Services/System/ProgramCheckerService.qml': '''
import Quickshell
Singleton {
  property var availableDiscordClients: []
  property var availableCodeClients: [{ name: "code" }, { name: "codium" }]
  property var availableEmacsClients: []
}
''',
    'Services/Power/PowerProfileService.qml': '''
import Quickshell
Singleton {
  property bool atmospheraPerformanceMode: false
}
''',
    'Services/Locker/LockOwnerService.qml': '''
import Quickshell
Singleton {
  function requestLock(reason, immediate) {}
}
''',
}

# Stands in for the installed module; samples finish when the case delivers them,
# also after they were cancelled, as a result already on its way does.
SAMPLER = {
    'qmldir': 'module ImvQml\nImvImageJob 1.0 ImvImageJob.qml\nsingleton ImvSamples 1.0 ImvSamples.qml\n',
    'ImvImageJob.qml': '''
import QtQuick
QtObject {
  id: job
  signal finished(int ticket, var result)
  function sample(source, width, height, position) { return ImvSamples.admit(job); }
  function cancel(ticket) {}
}
''',
    'ImvSamples.qml': '''
pragma Singleton
import QtQuick
QtObject {
  id: samples
  signal submitted(int ticket)
  property var jobs: ({})
  property int last: 0
  function admit(job) {
    const ticket = ++last;
    jobs[ticket] = job;
    Qt.callLater(() => samples.submitted(ticket));
    return ticket;
  }
  function deliver(ticket, result) { jobs[ticket].finished(ticket, result); }
}
''',
}

# Opening a pipe waits for the other side, so no step depends on elapsed time.
HELD_GENERATOR = '''
import os
from pathlib import Path
import runpy
import sys

pipes = Path(os.environ['THEME_PIPES'])
first = pipes / 'first'
held = os.environ['THEME_HOLD'] == 'generation' and '--sample-stdin' in sys.argv and not first.exists()
if held:
    first.write_text(str(os.getpid()))
    (pipes / 'held').write_text('held')
    (pipes / 'release').read_text()
elif first.exists() and Path('/proc', first.read_text()).exists():
    (pipes / 'overlap').write_text('overlap')
runpy.run_path(str(Path(__file__).with_name('production-template-processor.py')), run_name='__main__')
'''

# Holds only the first look for VS Code extensions.
HELD_LOOK = '''
import os
from pathlib import Path
import runpy
import sys

look = Path(os.environ['THEME_PIPES']) / 'look'
if os.environ['THEME_HOLD'] == 'look' and sys.argv[1] == '~/.vscode/extensions' and look.exists():
    look.read_text()
    look.unlink()
runpy.run_path(str(Path(__file__).with_name('production-vscode-helper.py')), run_name='__main__')
'''

# Waits in its first run only, with the colors of that run.
HELD_HOOK = '''
[templates.held]
input_path = "profile/primary.in"
output_path = "profile/primary"
post_hook = """
[ -e "$THEME_PIPES/first" ] || { touch "$THEME_PIPES/first"; echo held > "$THEME_PIPES/held"; cat "$THEME_PIPES/release"; }
echo '{{colors.primary.default.hex}}' > profile/applied
"""
'''

FAILING_HOOK = '''
[templates.first]
input_path = "profile/primary.in"
output_path = "profile/first"
post_hook = "exit 7"

[templates.second]
input_path = "profile/primary.in"
output_path = "profile/second"
'''


def create_shell(root):
    """Copy the theming services and their scripts; stub everything around them."""
    for name, text in STUBS.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('pragma Singleton\n' + text.lstrip())
    for name in ('AppThemeService.qml', 'ColorSchemeService.qml', 'SchemeSnapshot.js',
                 'TemplateProcessor.qml', 'TemplateRegistry.qml'):
        (root / 'Services/Theming').mkdir(exist_ok=True)
        shutil.copy2(ROOT / 'Services/Theming' / name, root / 'Services/Theming')
    shutil.copy2(ROOT / 'Commons/SettingsPaths.qml', root / 'Commons')
    shutil.copytree(ROOT / 'Scripts/bash', root / 'Scripts/bash')
    (root / 'Services/Control').mkdir()
    for path in (ROOT / 'Services/Control').glob('Hook*.qml'):
        shutil.copy2(path, root / 'Services/Control')
    (root / 'Helpers').mkdir()
    for path in [*(ROOT / 'Helpers').glob('*.js'), *(ROOT / 'Helpers').glob('OwnedProcess*.qml')]:
        shutil.copy2(path, root / 'Helpers')
    for name in ('Assets/Templates', 'Assets/ColorScheme/MacOS', 'Scripts/python/src/theming'):
        shutil.copytree(ROOT / name, root / name)
    shutil.copy2(ROOT / 'Scripts/python/src/settings_profile.py', root / 'Scripts/python/src')
    shutil.copy2(ROOT / 'Scripts/python/command-group.py', root / 'Scripts/python')
    for name, wrapper in (('template-processor.py', HELD_GENERATOR), ('vscode-helper.py', HELD_LOOK)):
        script = root / 'Scripts/python/src/theming' / name
        script.rename(script.with_name('production-' + name))
        script.write_text(wrapper.lstrip())
    module = root / 'imports/ImvQml'
    module.mkdir(parents=True)
    for name, text in SAMPLER.items():
        (module / name).write_text(text.lstrip())
    for name in ('profile', 'cache'):
        (root / name).mkdir()
    (root / 'profile/colors.json').write_text('{"mPrimary": "#000000"}')
    shutil.copy2(ROOT / 'Scripts/dev/fixtures/theme-ownership.qml', root / 'shell.qml')
    return root / 'shell.qml'


class ShellColors(unittest.TestCase):
    def generate(self, template):
        """Run the production generator on a solid sample with this palette template and one app template."""
        require_disk_backed_paths(os.environ.get('TMPDIR', ''))
        with TemporaryDirectory(dir=os.environ['TMPDIR']) as temp:
            path = Path(temp) / 'palette.json'
            if template is not None:
                path.write_text(template)
            app = Path(temp) / 'app'
            (Path(temp) / 'app.toml').write_text(f'[templates.app]\ninput_path = "{ROOT}/Assets/Templates/helix.toml"\n'
                                                 f'output_path = "{app}"\n')
            sample = {'width': 4, 'height': 4, 'rgba': base64.b64encode(bytes((32, 160, 64, 255)) * 16).decode()}
            run = subprocess.run([sys.executable, '-B', str(ROOT / 'Scripts/python/src/theming/template-processor.py'),
                                  '--sample-stdin', '--shell-colors', str(path), '--config', str(Path(temp) / 'app.toml')],
                                 input=json.dumps(sample) + '\n', capture_output=True, text=True, timeout=60)
            self.app_themed = app.exists()
            return run

    def test_palette_is_one_line_with_every_role(self):
        template = (ROOT / 'Assets/Templates/noctalia.json').read_text()
        run = self.generate(template)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertTrue(self.app_themed)
        lines = run.stdout.splitlines()
        self.assertEqual(len(lines), 1, run.stdout)
        self.assertTrue(lines[0].startswith('{"shellColors":'), lines[0])
        colors = json.loads(lines[0])['shellColors']
        self.assertEqual(set(colors), set(json.loads(template)))
        for role, color in colors.items():
            self.assertRegex(color, r'^#[0-9a-fA-F]{6}$', role)

    def test_broken_palette_is_no_colors_and_themes_no_app(self):
        for template in ('{"mPrimary": "{{colors.no_such_color.default.hex}}"}', '{"mPrimary": ', None):
            with self.subTest(template=template):
                run = self.generate(template)
                self.assertEqual((run.returncode, run.stdout, self.app_themed), (1, '', False))
                self.assertIn('Template error:', run.stderr)


class ShellAnswer(unittest.TestCase):
    def generate(self, answer):
        """Run the generator with an app template whose hook copies the shell's file.

        answer(folder, pipe) is called once the palette has arrived.
        """
        require_disk_backed_paths(os.environ.get('TMPDIR', ''))
        temporary = TemporaryDirectory(dir=os.environ['TMPDIR'])
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name).resolve()
        (folder / 'shell').write_text('old')
        (folder / 'app.in').write_text('{{colors.primary.default.hex}}')
        config = {'input_path': folder / 'app.in', 'output_path': folder / 'app',
                  'post_hook': f'cp "{folder}/shell" "{folder}/seen"'}
        (folder / 'theme.toml').write_text('[templates.app]\n' + ''.join(
            f'{key} = {json.dumps(str(value))}\n' for key, value in config.items()))
        sample = {'width': 4, 'height': 4, 'rgba': base64.b64encode(bytes((32, 160, 64, 255)) * 16).decode()}
        reader, writer = os.pipe()
        with subprocess.Popen([sys.executable, '-B', str(ROOT / 'Scripts/python/src/theming/template-processor.py'),
                               '--sample-stdin', '--shell-colors', str(ROOT / 'Assets/Templates/noctalia.json'),
                               '--shell-answer-fd', str(reader), '--config', str(folder / 'theme.toml')],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, pass_fds=(reader,)) as process:
            os.close(reader)
            with os.fdopen(writer, 'w') as pipe:
                process.stdin.write(json.dumps(sample) + '\n')
                process.stdin.flush()
                self.assertTrue(process.stdout.readline().startswith('{"shellColors":'))
                answer(folder, pipe)
            _, errors = process.communicate(timeout=60)
        return folder, process.returncode, errors

    def test_app_hooks_read_the_saved_colors(self):
        def save(folder, pipe):
            (folder / 'shell').write_text('new')
            pipe.write('saved\n')
        folder, code, errors = self.generate(save)
        self.assertEqual(code, 0, errors)
        self.assertEqual((folder / 'seen').read_text(), 'new')

    def test_generation_the_shell_left_writes_no_app_theme(self):
        folder, code, _ = self.generate(lambda folder, pipe: None)
        self.assertNotEqual(code, 0)
        self.assertFalse((folder / 'app').exists())


class EditorLookup(unittest.TestCase):
    def test_only_a_failed_look_is_an_error(self):
        require_disk_backed_paths(os.environ.get('TMPDIR', ''))
        with TemporaryDirectory(dir=os.environ['TMPDIR']) as temp:
            folder = Path(temp).resolve() / 'extensions'

            def look():
                run = subprocess.run([sys.executable, '-B', str(ROOT / 'Scripts/python/src/theming/vscode-helper.py'),
                                      str(folder)], capture_output=True, text=True, timeout=60)
                return run.returncode == 0, run.stdout.splitlines()

            self.assertEqual(look(), (True, []))
            folder.mkdir()
            self.assertEqual(look(), (True, []))
            extension = folder / 'atmosphera.atmospheratheme-1.0.0'
            extension.mkdir()
            self.assertEqual(look(), (True, [str(extension / 'themes/AtmospheraTheme-color-theme.json')]))
            folder.chmod(0)
            try:
                self.assertEqual(look(), (False, []))
            finally:
                folder.chmod(0o700)


class ThemeOwnership(unittest.TestCase):
    def run_case(self, case, hold='', installed=False, folders=None, user_templates=''):
        """Run one case. folders names variables and the folder or file, below the work folder, each points to."""
        require_disk_backed_paths(os.environ.get('TMPDIR', ''))
        with TemporaryDirectory(dir=os.environ['TMPDIR']) as temp:
            root = Path(temp).resolve()
            shell = create_shell(root / 'shell')
            for name in ('home', 'runtime', 'state', 'data', 'xdg-cache', 'pipes'):
                (root / name).mkdir(mode=0o700)
            for name in ('held', 'release', 'hook', 'look'):
                os.mkfifo(root / 'pipes' / name)
            (root / 'home/.config').mkdir()
            if folders and 'THEME_HYPR' in folders:
                (root / folders['THEME_HYPR']).mkdir(parents=True)
                (root / folders['THEME_HYPR'] / 'hyprland.conf').touch()
            (root / 'shell/profile/user-templates.toml').write_text(user_templates)
            (root / 'shell/profile/primary.in').write_text('{{colors.primary.default.hex}}')
            if installed:
                (root / 'home/.vscode/extensions/atmosphera.atmospheratheme-1.0.0').mkdir(parents=True)
            env = dict(os.environ, QT_QPA_PLATFORM='offscreen', HOME=str(root / 'home'),
                       XDG_CONFIG_HOME=str(root / 'home/.config'), XDG_RUNTIME_DIR=str(root / 'runtime'),
                       XDG_CACHE_HOME=str(root / 'xdg-cache'), XDG_STATE_HOME=str(root / 'state'),
                       XDG_DATA_HOME=str(root / 'data'), QML_IMPORT_PATH=str(shell.parent / 'imports'),
                       PYTHONDONTWRITEBYTECODE='1', THEME_CASE=case,
                       THEME_PIPES=str(root / 'pipes'), THEME_HOLD=hold,
                       ATMOSPHERA_CONFIG_DIR=str(root / 'shell/profile'))
            env.pop('HYPRLAND_CONFIG', None)
            env.update((name, str(root / path)) for name, path in (folders or {}).items())
            process = subprocess.Popen(['qs', '-p', str(shell), '--no-color'], env=env, text=True,
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       start_new_session=True)
            try:
                log, _ = process.communicate(timeout=30)
            except subprocess.TimeoutExpired:
                self.stop(process)
                log, _ = process.communicate()
                self.fail(f'{case} did not settle\n{log}')
            finally:
                self.stop(process)
            self.assertEqual(process.returncode, 0, log)
            self.assertIn('THEME PASS', log)

    @staticmethod
    def stop(process):
        """End the shell and any generator a failed case left waiting on a pipe."""
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def test_wallpaper_colors_are_on_disk_when_announced(self):
        self.run_case('colors')

    def test_wallpaper_colors_with_app_templates(self):
        self.run_case('colors-templates')

    def test_nano_gets_the_new_wallpaper_colors(self):
        self.run_case('nano', hold='generation')

    def test_hyprland_gets_colors_where_its_config_includes_them(self):
        self.run_case('hyprland', folders={'HYPRLAND_CONFIG': 'own/hypr/hyprland.conf', 'THEME_HYPR': 'own/hypr'})

    def test_hyprland_colors_follow_the_config_home(self):
        self.run_case('hyprland', folders={'XDG_CONFIG_HOME': 'xdg', 'THEME_HYPR': 'xdg/hypr'})

    def test_hyprtoolkit_gets_colors_in_the_config_home(self):
        self.run_case('hyprtoolkit', folders={'XDG_CONFIG_HOME': 'xdg', 'HYPRLAND_CONFIG': 'own/hypr/hyprland.conf'})

    def test_hyprland_folder(self):
        self.run_case('hyprland-folder')

    def test_unsaved_wallpaper_colors_are_reported(self):
        self.run_case('unsaved')

    def test_queued_work_ends_with_wallpaper_colors(self):
        self.run_case('pending')

    def test_late_sample_starts_nothing(self):
        self.run_case('sample')

    def test_replaced_generation_is_gone_and_the_scheme_stays(self):
        self.run_case('generation', hold='generation')

    def test_replaced_generation_is_gone_before_the_next_one_writes(self):
        self.run_case('generation-templates', hold='generation')

    def test_replaced_hook_cannot_apply_old_colors(self):
        self.run_case('late-hook', user_templates=HELD_HOOK)

    def test_interrupted_hook_runs_again_for_the_same_colors(self):
        self.run_case('owed-hook', user_templates=HELD_HOOK)

    def test_failed_hook_is_shown_and_keeps_colors_and_other_templates(self):
        self.run_case('failed-hook', user_templates=FAILING_HOOK)

    def test_failure_texts(self):
        self.run_case('failure-texts')

    def test_same_waiting_request_is_one_generation(self):
        self.run_case('requests')

    def test_wallpaper_hook_sees_the_colors_of_its_change(self):
        self.run_case('hook-colors')

    def test_wallpaper_hook_sees_the_colors_of_its_workspace_change(self):
        self.run_case('hook-workspace-colors')

    def test_wallpaper_hook_does_not_wait_for_colors_nobody_makes(self):
        self.run_case('hook-no-colors')

    def test_wallpaper_hook_runs_when_its_colors_failed(self):
        self.run_case('hook-failed-colors')

    def test_wallpaper_hooks_run_when_their_colors_were_replaced(self):
        self.run_case('hook-replaced', hold='generation')

    def test_held_wallpaper_hook_still_runs(self):
        self.run_case('hook')

    def test_generator_output_lines(self):
        self.run_case('lines')

    def test_editor_installed_later_gets_its_theme(self):
        self.run_case('editor-installed')

    def test_editor_installed_later_gets_its_theme_from_the_wallpaper(self):
        self.run_case('editor-installed-wallpaper')

    def test_editor_found_after_the_first_generation_is_themed_once(self):
        self.run_case('editor-late-look', hold='look', installed=True)

    def test_new_editor_repeats_the_request_a_plugin_made(self):
        self.run_case('editor-repeat', hold='look', installed=True)

    def test_new_editor_repeats_no_wallpaper_request_once_they_are_off(self):
        self.run_case('editor-repeat-off', hold='look', installed=True)

    def test_editor_paths(self):
        self.run_case('editor-paths')


if __name__ == '__main__':
    unittest.main()
