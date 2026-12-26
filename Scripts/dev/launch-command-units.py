#!/usr/bin/env python3
"""The word list built for a launch, and the shell text that carries one, VM only."""
import json
import subprocess
import unittest

from service_fixture import probe, service_fixture

WORDS = ['a b', "it's", '$x', 'a,b', 'end\n', '\u00fc\U0001f600', '']
UNITS = probe('''
    function run(): string {
      const failures = [];
      const same = (name, actual, expected) => {
        if (JSON.stringify(actual) !== JSON.stringify(expected))
          failures.push(name + ": " + JSON.stringify(actual));
      };
      const compose = changes => Launch.compose(Object.assign({command: ["app", "a b"], terminalCommand: "term -e", prefix: ""}, changes));
      same("words", Launch.words("  run  --flag "), ["run", "--flag"]);
      same("no words", Launch.words(undefined), []);
      same("plain", compose({}), ["app", "a b"]);
      same("arguments", compose({arguments: [1, ""]}), ["app", "a b", "1", ""]);
      same("terminal", compose({terminal: true}), ["term", "-e", "app", "a b"]);
      same("no terminal is set", compose({terminal: true, terminalCommand: ""}), ["app", "a b"]);
      same("prefix comes first", compose({terminal: true, prefix: "run  -x"}), ["run", "-x", "term", "-e", "app", "a b"]);
      same("nothing to run", compose({command: [], arguments: ["x"], prefix: "run", terminal: true}), []);
      same("no command", compose({command: undefined}), []);
      same("environment", Launch.withEnvironment(["app"], [{key: " A ", value: "1 2"}, {key: " ", value: "x"}, null, {key: "B"}]), ["env", "A=1 2", "B=", "app"]);
      same("no environment", Launch.withEnvironment(["app"], [{key: ""}]), ["app"]);
      same("no folder", Launch.inDirectory(["app"], ""), ["app"]);
      same("quote", ShellText.quote("it's"), "'it'\\\\''s'");
      same("bytes", ShellText.octalBytes("'\\u00fc,"), "\\\\0047\\\\0303\\\\0274\\\\0054");
      return JSON.stringify(failures);
    }
    function folder(directory: string): string {
      return JSON.stringify(Launch.inDirectory(["sh", "-c", 'printf "%s|" "$PWD" "$@"', "sh", "a b"], directory));
    }
    function text(words: string): string {
      return ShellText.fromArgv(JSON.parse(words));
    }
''', 'import "Helpers/LaunchCommand.js" as Launch\nimport "Helpers/ShellText.js" as ShellText')


class LaunchCommandUnits(unittest.TestCase):
    def test_words(self):
        with service_fixture('launch-command') as fixture:
            fixture.start(UNITS)
            self.assertEqual(json.loads(fixture.call('run')), [])

            def started_in(directory):
                return subprocess.run(json.loads(fixture.call('folder', directory)), cwd='/usr', capture_output=True, text=True, check=True).stdout
            self.assertEqual(started_in('/usr/lib'), '/usr/lib|a b|')
            self.assertEqual(started_in('/missing folder'), '/usr|a b|')
            text = fixture.call('text', json.dumps(['printf', r'%s\0'] + WORDS)).rstrip('\n')
            self.assertRegex(text, r'^eval "\$\(printf %b "[A-Za-z0-9_.\\-]+"\)"$')
            printed = subprocess.run(['sh', '-c', text], capture_output=True, check=True).stdout
            self.assertEqual(printed.decode().split('\0')[:-1], WORDS)


if __name__ == '__main__':
    unittest.main(verbosity=2)
