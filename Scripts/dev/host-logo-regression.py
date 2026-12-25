#!/usr/bin/env python3
"""The distribution logo, over a controlled icon theme and controlled file lookups."""
import json
import subprocess
import unittest

from service_fixture import ROOT, probe, service_fixture, singleton


SERVICE = 'Services/System/HostService.qml'
MODULE = {
    'qmldir': 'module XdgIcon\nsingleton Theme 1.0 Theme.qml\nXdgIcon 1.0 XdgIcon.qml\n',
    'Theme.qml': singleton('property var icons: ({})'),
    'XdgIcon.qml': '''import QtQuick
QtObject {
  property string name
  property int size: 48
  property url path: Theme.icons[name] ?? ""
  readonly property bool found: String(path) !== ""
}
''',
}
# Holds the file lookup of a logo until the test answers it: a path, or nothing.
# Every other use of sh goes to the real one.
SHELL = '''#!/bin/bash
[[ "$*" =~ /usr/share/pixmaps/([a-z-]+)\\.svg ]] || exec /bin/sh "$@"
name=${BASH_REMATCH[1]}
echo "$name" >> "$WORK/lookups"
turn=$(grep -cx "$name" "$WORK/lookups")
until [ -e "$WORK/answer-$name-$turn" ]; do
  [ -d "$WORK" ] || exit 1
  sleep 0.02
done
path=$(cat "$WORK/answer-$name-$turn")
[ -n "$path" ] || exit 1
printf %s "$path"
'''
SERVICE_PROBE = probe('''
    function theme(icons: string): void { Theme.icons = JSON.parse(icons); }
    function resolve(name: string): void { HostService.resolveLogo(name); }
    function state(): string { return JSON.stringify({"logo": String(HostService.osLogo), "shown": String(shown.source)}); }
''', 'import XdgIcon\nimport qs.Services.System', '''
  Image { id: shown; source: HostService.osLogo }
''')
UNITS = probe('''
    function command(paths: string): string { return JSON.stringify(HostLogo.probeCommand(JSON.parse(paths))); }
    function run(): string {
      const failures = [];
      const same = (name, actual, expected) => {
        if (JSON.stringify(actual) !== JSON.stringify(expected))
          failures.push(name + ": " + JSON.stringify(actual));
      };
      const paths = HostLogo.candidates("arch");
      same("first places", paths.slice(0, 4), ["/usr/share/pixmaps/arch.svg", "/usr/share/pixmaps/arch.png",
          "/usr/share/icons/hicolor/scalable/apps/arch.svg", "/usr/share/icons/hicolor/512x512/apps/arch.svg"]);
      same("last place", paths[paths.length - 1], "/usr/share/icons/arch/apps/arch.png");
      same("each place once", [paths.length, new Set(paths).size], [46, 46]);
      same("no name", HostLogo.candidates(""), []);
      same("a file wins", HostLogo.select("file:///a", "file:///b"), "file:///a");
      same("else the theme", HostLogo.select("", "file:///b"), "file:///b");
      const probed = (success, stdout) => HostLogo.probedPath({"success": success, "stdout": stdout}, ["/a", "/b"]);
      same("lookup results", [probed(true, "/a"), probed(false, "/a"), probed(true, "/c")], ["/a", "", ""]);
      return JSON.stringify(failures);
    }
''', 'import "Helpers/HostLogo.js" as HostLogo')


class HostLogo(unittest.TestCase):
    def fixture(self):
        context = service_fixture('host-logo')
        fixture = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        return fixture

    def started(self):
        self.shell = fixture = self.fixture()
        for name, text in MODULE.items():
            path = fixture.work / 'modules/XdgIcon' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        # Only the test names logos, not the system it runs on.
        system = fixture.work / 'os-release'
        system.write_text('NAME="Fixture"\nID=fixture\n')
        source = (ROOT / SERVICE).read_text()
        self.assertEqual(source.count('"/etc/os-release"'), 1)
        fixture.write(SERVICE, source.replace('"/etc/os-release"', json.dumps(str(system))))
        fixture.program('sh', SHELL)
        fixture.start(SERVICE_PROBE)

    def resolve(self, name):
        """Returns once the lookup is waiting for its answer."""
        turn = self.shell.lines('lookups').count(name) + 1
        self.shell.call('resolve', name)
        self.shell.wait(lambda: self.shell.lines('lookups').count(name) == turn, f'lookup {turn} of {name}')

    def answer(self, name, path='', turn=1):
        staged = self.shell.work / 'staged-answer'
        staged.write_text(path)
        staged.rename(self.shell.work / f'answer-{name}-{turn}')

    def theme(self, **icons):
        self.shell.call('theme', json.dumps(icons))

    def settled(self, name):
        """The service reports each lookup it finished in the log."""
        self.shell.wait(lambda: self.finished() > self.reported, f'lookup of {name} finished')
        self.reported = self.finished()

    def finished(self):
        text = self.shell.log.read_text(errors='replace')
        return text.count('HostService Found ') + text.count('No distro logo found')

    def assert_logo(self, uri):
        self.assertEqual(self.shell.state(), {'logo': uri, 'shown': uri})

    def test_a_failed_file_lookup_keeps_the_theme_logo(self):
        self.started()
        self.theme(themed='file:///theme/themed.svg')
        self.resolve('themed')
        self.assert_logo('file:///theme/themed.svg')
        self.reported = self.finished()
        self.answer('themed')
        self.settled('themed')
        self.assert_logo('file:///theme/themed.svg')

    def test_a_found_file_wins_and_the_theme_can_still_change(self):
        self.started()
        self.resolve('both')
        self.reported = self.finished()
        self.answer('both', '/usr/share/pixmaps/both.svg')
        self.settled('both')
        self.assert_logo('file:///usr/share/pixmaps/both.svg')
        self.theme(both='file:///theme/both.svg')
        self.assert_logo('file:///usr/share/pixmaps/both.svg')

    def test_the_theme_answers_after_the_file_lookup_failed(self):
        self.started()
        self.resolve('late')
        self.reported = self.finished()
        self.answer('late')
        self.settled('late')
        self.assert_logo('')
        self.theme(late='file:///theme/late.svg')
        self.assert_logo('file:///theme/late.svg')

    def test_an_older_lookup_cannot_answer_for_a_newer_one(self):
        self.started()
        self.resolve('first')
        self.resolve('second')
        self.resolve('first')
        self.reported = self.finished()
        self.answer('first', '/usr/share/pixmaps/first.svg', turn=1)
        self.answer('second', '/usr/share/pixmaps/second.svg')
        self.answer('first', '/usr/share/pixmaps/first.png', turn=2)
        self.shell.wait(lambda: self.shell.state()['logo'], 'the newest lookup answers')
        self.assert_logo('file:///usr/share/pixmaps/first.png')
        self.assertEqual(self.finished(), self.reported + 1)

    def test_no_name_means_no_logo(self):
        self.started()
        self.theme(themed='file:///theme/themed.svg')
        self.resolve('themed')
        self.assert_logo('file:///theme/themed.svg')
        self.shell.call('resolve', ' ')
        self.assert_logo('')

    def test_the_rules(self):
        fixture = self.fixture()
        fixture.start(UNITS)
        self.assertEqual(json.loads(fixture.call('run')), [])

    def test_the_lookup_takes_paths_as_they_are(self):
        fixture = self.fixture()
        fixture.start(UNITS)
        folder = fixture.work / 'logos'
        folder.mkdir()
        odd = [str(folder / name) for name in ('missing.svg', '$(touch hit) "50%#".svg', 'later.png')]
        for path in odd[1:]:
            with open(path, 'w'):
                pass
        command = json.loads(fixture.call('command', json.dumps(odd)))
        found = subprocess.run(command, cwd=folder, capture_output=True, text=True, timeout=30)
        self.assertEqual((found.returncode, found.stdout), (0, odd[1]))
        self.assertFalse((folder / 'hit').exists())
        missing = subprocess.run(json.loads(fixture.call('command', json.dumps(odd[:1]))), capture_output=True, timeout=30)
        self.assertEqual((missing.returncode, missing.stdout), (1, b''))


if __name__ == '__main__':
    unittest.main()
