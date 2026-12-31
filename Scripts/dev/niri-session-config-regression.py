#!/usr/bin/env python3
"""Exercise the CLI transaction with real niri and a private Arch guest profile."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import unittest


class SessionConfig(unittest.TestCase):
    def setUp(self):
        self.home = WORK / self._testMethodName
        self.niri = self.home / '.config' / 'niri'
        self.niri.mkdir(parents=True)
        self.base = self.niri / 'config.kdl'
        self.wrapper = self.niri / 'atmosphera-session.kdl'
        self.baseline = self.niri / 'atmosphera.kdl'
        self.baseline_source = self.home / 'installed.kdl'
        self.baseline_source.write_text('prefer-no-csd\n')
        self.snippets = self.niri.parent / 'atmosphera/niri.d'
        self.snippets.mkdir(parents=True)
        self.env = os.environ | {'HOME': str(self.home), 'XDG_CONFIG_HOME': str(self.niri.parent),
                                 'XDG_DATA_DIRS': str(self.home / 'data'),
                                 'XDG_RUNTIME_DIR': str(self.home / 'no-desktop')}
        for key in ('NIRI_SOCKET', 'NIRI_CONFIG', 'DBUS_SESSION_BUS_ADDRESS', 'WAYLAND_DISPLAY'):
            self.env.pop(key, None)

    def command(self, *args):
        return subprocess.run(args, env=self.env, cwd=self.home, capture_output=True, text=True, timeout=30)

    def setup(self):
        return self.command('bash', str(SOURCE / 'Scripts/bash/atmosphera-niri-setup'))

    def assert_ok(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def assert_valid(self):
        self.assert_ok(self.command('niri', 'validate', '--config', str(self.wrapper)))

    def generate(self, *args):
        helper = SOURCE / 'Scripts/python/src/niri/session-config.py'
        return self.command('python3', '-B', str(helper), '--directory', str(self.niri),
                            '--baseline', str(self.baseline_source), *args)

    def load_module(self):
        spec = importlib.util.spec_from_file_location('session_config', SOURCE / 'Scripts/python/src/niri/session-config.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_spawns_shell_recognizes_the_command_not_the_line(self):
        module = self.load_module()
        for line, expected in (('spawn-at-startup "atmosphera"', True),
                               ('  spawn-at-startup r"/usr/bin/atmosphera"; // Mine', True),
                               ('spawn-at-startup "qs" "-n" "-c" "atmosphera"', True),
                               ('spawn-at-startup "atmosphera" /-"unused" /- a="b"', True),
                               ('spawn-at-startup /-"env" "atmosphera"', True),
                               ('/-spawn-at-startup "atmosphera"', False), ('// spawn-at-startup "atmosphera"', False),
                               ('spawn-at-startup "waybar" /-"atmosphera"', False), ('spawn-at-startup "waybar"', False),
                               ('spawn-at-startup "sh" "-c" "sleep 1; atmosphera"', None),
                               ('spawn-sh-at-startup "atmosphera"', None),
                               ('', False)):
            with self.subTest(line=line):
                self.assertEqual(module.spawns_shell(line.encode()), expected)

    def test_config_on_disk_is_read_through_its_includes(self):
        module = self.load_module()
        removed = self.niri / 'gone.kdl'
        self.base.write_text('include "atmosphera.kdl"\n')
        self.baseline.write_text('spawn-at-startup "atmosphera"\ninclude "gone.kdl" optional=true\n')
        self.wrapper.write_text('include "config.kdl"\n')
        self.assertIs(module.config_starts_shell(self.wrapper), True)
        self.assertTrue(module.names_removed_file(self.wrapper, removed))
        removed.touch()
        self.assertFalse(module.names_removed_file(self.wrapper, removed))
        self.baseline.write_text('prefer-no-csd\n')
        self.assertIs(module.config_starts_shell(self.wrapper), False)
        self.assertFalse(module.names_removed_file(self.wrapper, self.niri / 'other.kdl'))
        for unsure in ('spawn-at-startup "atmosphera"\nunfinished {\n', 'spawn-at-startup "atmosphera"\nnot-an-option\n'):
            self.wrapper.write_text(unsure)
            self.assertIsNone(module.config_starts_shell(self.wrapper))
        self.assertIsNone(module.config_starts_shell(None))

    def test_failed_setup_describes_the_next_start(self):
        module = self.load_module()
        for enrolled, spawned, expected in (
                ('yes', True, 'twice'), ('yes', None, 'twice'), ('yes', False, 'but systemd does'),
                ('unknown', True, 'twice'), ('unknown', None, 'twice'), ('unknown', False, 'may not start'),
                ('no', True, 'and systemd does not'), ('no', None, 'may not start'), ('no', False, 'may not start')):
            with self.subTest(enrolled=enrolled, spawned=spawned):
                self.assertIn(expected, module.describe_startup(enrolled, spawned))

    def test_render_baseline_preserves_unrelated_nodes_and_line_endings(self):
        module = self.load_module()
        keep = b'// A comment\r\nspawn-at-startup "other"\r\n'
        legacy_spawn = b'spawn-at-startup "qs" "-n" "-c" "atmosphera"\r\n'
        launcher_spawn = b'spawn-at-startup "atmosphera"\r\n'
        baseline = keep + legacy_spawn + launcher_spawn
        self.assertEqual(module.render_baseline(baseline, False), baseline)
        self.assertEqual(module.render_baseline(baseline, True), keep)

    def test_installed_baseline_keeps_launcher_only_for_spawn_route(self):
        self.mock_systemd()
        self.base.write_text('prefer-no-csd\n')
        template = (SOURCE / 'Configs/niri/atmosphera.kdl').read_bytes()
        spawn = b'spawn-at-startup "atmosphera"\n'
        self.assertIn(spawn, template)
        self.baseline_source.write_bytes(template)

        self.assert_ok(self.generate())
        self.assertEqual(self.baseline.read_bytes(), template)
        self.wants_link.touch()
        self.assert_ok(self.generate())
        self.assertEqual(self.baseline.read_bytes(), template.replace(spawn, b''))
        self.assert_valid()

    def test_refreshes_linked_baseline_from_installed_source(self):
        # The old baseline is deliberately invalid: validation must substitute
        # the candidate even under an existing user include of a linked file.
        self.base.write_text('include \\\n "optional"=false r"atmosphera.kdl"\ninclude "unrelated.kdl"\n')
        (self.niri / 'unrelated.kdl').write_text('hotkey-overlay { skip-at-startup; }\n')
        referent = self.home / 'managed.kdl'
        referent.write_text('unknown-old-rules\n')
        self.baseline.symlink_to(referent)
        self.assert_ok(self.generate())
        self.baseline_source.write_text('hotkey-overlay { skip-at-startup; }\n')
        self.assert_ok(self.generate())
        self.assertTrue(self.baseline.is_symlink())
        self.assertEqual(referent.read_bytes(), self.baseline_source.read_bytes())
        self.assert_valid()

    def mock_systemd(self):
        tools = self.home / 'bin'
        tools.mkdir()
        systemctl = tools / 'systemctl'
        systemctl.write_text('''#!/bin/sh
if [ -e "$MOCK_NIRI_STARTED" ]; then MOCK_NIRI_STATE=active; fi
if [ -n "$MOCK_FAILURES" ] && [ -s "$MOCK_FAILURES" ]; then
  outcome=$(head -n 1 "$MOCK_FAILURES")
  sed -i 1d "$MOCK_FAILURES"
  if [ "$outcome" != pass ]; then
    echo 'Failed to get properties: Connection timed out' >&2
    exit 1
  fi
fi
printf '%s\\n' "$*" >> "$MOCK_CALLS"
case "$2 $3" in
  "is-active niri.service") printf '%s\\n' "$MOCK_NIRI_STATE" ;;
  "show -p") printf '%s\\n' "$MOCK_SHELL_STATE" ;;
  "show atmosphera.service")
    printf 'LoadState=%s\\nFragmentPath=%s\\n' "$MOCK_SHELL_STATE" "$MOCK_SHELL_FILE" ;;
  "show niri.service")
    printf 'ActiveState=%s\\n' "$MOCK_NIRI_STATE"
    if [ -f "$MOCK_WANTS_LINK" ]; then printf 'Wants=atmosphera.service\\n'; fi ;;
  "show graphical-session.target") printf 'Requires=%s\\n' "$MOCK_GRAPHICAL_REQUIRES" ;;
  "add-wants niri.service")
    if [ "$MOCK_ADD_WANTS" != yes ]; then exit 1; fi
    if [ ! -e "$MOCK_WANTS_LINK" ]; then
      for spawn in 'spawn-at-startup "qs" "-n" "-c" "atmosphera"' 'spawn-at-startup "atmosphera"'; do
        grep -Fqx "$spawn" "$MOCK_BASELINE" || exit 1
      done
      ln -s "$MOCK_SHELL_FILE" "$MOCK_WANTS_LINK"
    fi
    if [ -n "$MOCK_ADOPTER" ]; then MOCK_RACED_FILE= MOCK_ADOPTER= sh -c "$MOCK_ADOPTER"; fi
    if [ -n "$MOCK_RACED_FILE" ]; then echo "$MOCK_RACED_LINE" >> "$MOCK_RACED_FILE"; fi ;;
  "daemon-reload ") ;;
  "disable atmosphera.service")
    if flock -n "$XDG_RUNTIME_DIR/atmosphera-niri-enrollment.lock" true; then echo 'disabled without the lock' >> "$MOCK_CALLS"; fi
    rm -f "$MOCK_WANTS_LINK" ;;
  *) exit 2 ;;
esac
''')
        systemctl.chmod(0o700)
        busctl = tools / 'busctl'
        busctl.write_text('''#!/bin/sh
if [ "$MOCK_RUNTIME_ONLY" = yes ]; then
  printf '{"data":["%s"]}\\n' "$XDG_RUNTIME_DIR"
else
  printf '{"data":["%s"]}\\n' "$MOCK_UNIT_PATH"
fi
''')
        busctl.chmod(0o700)
        unit_path = self.home / 'units'
        runtime_unit_path = Path(self.env['XDG_RUNTIME_DIR'])
        shell = unit_path / 'atmosphera.service'
        for directory in (unit_path, runtime_unit_path):
            for unit, kind in (('niri.service', 'wants'), ('graphical-session.target', 'requires')):
                dependencies = directory / f'{unit}.{kind}'
                dependencies.mkdir(parents=True)
                (dependencies / shell.name).symlink_to(shell)
        shell.write_text('[Service]\nExecStart=/usr/bin/true\n')
        self.env['PATH'] = str(tools) + os.pathsep + self.env['PATH']
        self.wants_link = self.home / 'wants-atmosphera'
        self.failures = self.home / 'systemctl-failures'
        self.calls = self.home / 'systemctl-calls'
        private = runtime_unit_path / 'systemd/private'
        private.parent.mkdir()
        private.touch()
        self.env.update(MOCK_NIRI_STATE='active', MOCK_SHELL_STATE='loaded',
                        MOCK_WANTS_LINK=str(self.wants_link), MOCK_GRAPHICAL_REQUIRES='',
                        MOCK_ADD_WANTS='no', MOCK_BASELINE=str(self.baseline),
                        MOCK_SHELL_FILE=str(shell), MOCK_UNIT_PATH=str(unit_path),
                        MOCK_FAILURES=str(self.failures), MOCK_CALLS=str(self.calls), MOCK_RACED_FILE='',
                        MOCK_RACED_LINE='edited-into-something-invalid',
                        MOCK_ADOPTER='', MOCK_NIRI_STARTED=str(self.home / 'niri-started'))

    def mock_real_enrollment(self):
        """Let add-wants create the link that enrollment is read from."""
        self.wants_link = Path(self.env['MOCK_UNIT_PATH']) / 'niri.service.wants/atmosphera.service'
        self.wants_link.unlink()
        self.env.update(MOCK_WANTS_LINK=str(self.wants_link), MOCK_ADD_WANTS='yes')

    def test_auto_systemd_route_requires_enrollment(self):
        self.mock_systemd()
        self.base.write_text('prefer-no-csd\n')
        spawn = b'spawn-at-startup "qs" "-n" "-c" "atmosphera"\n'
        self.baseline_source.write_bytes(spawn)
        for state, shell, enrolled, target, expected in (
                ('active', 'loaded', False, '', spawn),
                ('active', 'loaded', True, '', b''),
                ('active', 'loaded', False, 'atmosphera.service', b''),
                ('inactive', 'loaded', True, '', spawn),
                ('active', 'not-found', True, '', spawn)):
            with self.subTest(state=state, shell=shell, enrolled=enrolled, target=target):
                self.env.update(MOCK_NIRI_STATE=state, MOCK_SHELL_STATE=shell,
                                MOCK_GRAPHICAL_REQUIRES=target)
                if enrolled:
                    self.wants_link.touch()
                else:
                    self.wants_link.unlink(missing_ok=True)
                self.assert_ok(self.generate())
                self.assertEqual(self.baseline.read_bytes(), expected)

    def test_explicit_systemd_route_cannot_bypass_enrollment(self):
        self.mock_systemd()
        self.base.write_text('prefer-no-csd\n')
        spawn = b'spawn-at-startup "qs" "-n" "-c" "atmosphera"\n'
        self.baseline_source.write_bytes(spawn)
        self.assert_ok(self.generate('--systemd-route=no'))
        previous = self.baseline.read_bytes(), self.wrapper.read_bytes()
        result = self.generate('--systemd-route=yes')
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.baseline.read_bytes(), self.wrapper.read_bytes()), previous)
        self.wants_link.touch()
        self.assert_ok(self.generate('--systemd-route=yes'))
        self.assertEqual(self.baseline.read_bytes(), b'')
        self.assert_ok(self.generate('--systemd-route=no'))
        self.assertEqual(self.baseline.read_bytes(), spawn)

    def test_setup_enrolls_systemd_before_removing_spawn(self):
        self.mock_systemd()
        self.base.write_text('prefer-no-csd\n')
        spawns = b'spawn-at-startup "qs" "-n" "-c" "atmosphera"\n', b'spawn-at-startup "atmosphera"\n'
        self.baseline_source.write_bytes(b''.join(spawns))
        self.assert_ok(self.generate('--systemd-route=no'))
        previous = self.baseline.read_bytes(), self.wrapper.read_bytes()
        result = self.setup()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.baseline.read_bytes(), self.wrapper.read_bytes()), previous)
        self.env['MOCK_ADD_WANTS'] = 'yes'
        self.base.write_text('not-a-niri-option {}\n')
        self.assertIn('Niri validation failed', self.setup().stderr)
        self.assertFalse(self.wants_link.exists())
        self.assertEqual((self.baseline.read_bytes(), self.wrapper.read_bytes()), previous)
        self.base.write_text('prefer-no-csd\n')
        self.assert_ok(self.setup())
        self.assertTrue(self.wants_link.exists())
        for spawn in spawns:
            self.assertNotIn(spawn, self.baseline.read_bytes())
        self.assert_valid()

    def enrolled_setup(self):
        self.mock_systemd()
        self.mock_real_enrollment()
        self.base.write_text('prefer-no-csd\n')
        self.baseline_source.write_bytes(
            b'prefer-no-csd\nspawn-at-startup "qs" "-n" "-c" "atmosphera"\nspawn-at-startup "atmosphera"\n')
        self.assert_ok(self.generate('--systemd-route=no'))
        self.assert_ok(self.setup())
        self.assertTrue(self.wants_link.is_symlink())
        self.assertNotIn(b'spawn-at-startup', self.baseline.read_bytes())

    def test_failed_probe_leaves_enrollment_and_files_alone(self):
        self.enrolled_setup()
        i18n = self.niri / 'atmosphera-i18n.kdl'
        i18n.unlink(missing_ok=True)
        previous = self.baseline.read_bytes(), self.wrapper.read_bytes(), os.readlink(self.wants_link)
        for failures in (1, 50):
            with self.subTest(failures=failures):
                self.failures.write_text('fail\n' * failures)
                self.calls.write_text('')
                result = self.setup()
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn('nothing was changed', result.stderr)
                self.assertEqual((self.baseline.read_bytes(), self.wrapper.read_bytes(), os.readlink(self.wants_link)), previous)
                self.assertNotIn('disable', self.calls.read_text())
                self.assertFalse(i18n.exists())
        self.failures.unlink()
        self.assert_ok(self.setup())

    def test_setup_stopped_at_its_second_probe_does_not_deny_its_files(self):
        self.mock_systemd()
        self.mock_real_enrollment()
        self.base.write_text('prefer-no-csd\n')
        self.failures.write_text('pass\npass\nfail\n')  # The first probe asks twice.
        result = self.setup()
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn('did not confirm', result.stderr)
        self.assertTrue((self.niri / 'atmosphera-i18n.kdl').exists())
        self.assertFalse(self.wrapper.exists() or self.baseline.exists() or self.wants_link.is_symlink())
        self.assertNotIn('nothing was changed', result.stderr)

    def test_failed_probe_keeps_the_published_route_on_regeneration(self):
        self.enrolled_setup()
        for route, spawns in (('auto', False), ('no', True)):
            with self.subTest(published=route):
                self.assert_ok(self.generate(f'--systemd-route={route}'))
                previous = self.baseline.read_bytes()
                self.assertEqual(b'spawn-at-startup' in previous, spawns)
                self.failures.write_text('fail\n' * 50)
                result = self.generate()
                self.assert_ok(result)
                self.assertIn('Systemd did not answer', result.stderr)
                self.assertEqual(self.baseline.read_bytes(), previous)
                self.failures.unlink()

    def test_probe_answers(self):
        self.mock_systemd()

        def answer():
            result = self.generate('--detect-systemd-route')
            self.assert_ok(result)
            return result.stdout.strip()

        for niri, shell, expected in (('active', 'loaded', 'yes'), ('inactive', 'loaded', 'no'),
                                      ('failed', 'loaded', 'no'), ('active', 'not-found', 'no'),
                                      ('activating', 'loaded', 'unknown'), ('active', '', 'unknown')):
            with self.subTest(niri=niri, shell=shell):
                self.env.update(MOCK_NIRI_STATE=niri, MOCK_SHELL_STATE=shell)
                self.assertEqual(answer(), expected)
        self.failures.write_text('fail\n' * 50)
        self.assertEqual(answer(), 'unknown')
        # Without a user manager the same failure is a confirmed no.
        (Path(self.env['XDG_RUNTIME_DIR']) / 'systemd/private').unlink()
        self.assertEqual(answer(), 'no')

    def test_confirmed_spawn_route_replaces_an_enrollment(self):
        self.enrolled_setup()
        self.env['MOCK_NIRI_STATE'] = 'inactive'
        self.calls.write_text('')
        self.assert_ok(self.setup())
        self.assertIn(b'spawn-at-startup "atmosphera"\n', self.baseline.read_bytes())
        self.assertIn('--user disable atmosphera.service', self.calls.read_text())

    def test_failed_setup_withdraws_only_its_own_enrollment(self):
        self.mock_systemd()
        self.mock_real_enrollment()
        self.base.write_text('prefer-no-csd\n')
        self.baseline_source.write_bytes(
            b'spawn-at-startup "qs" "-n" "-c" "atmosphera"\nspawn-at-startup "atmosphera"\n')
        self.assert_ok(self.generate('--systemd-route=no'))
        previous = self.baseline.read_bytes(), self.wrapper.read_bytes()
        other = self.wants_link.with_name('other.service')
        other.symlink_to('/dev/null')
        self.env['MOCK_RACED_FILE'] = str(self.base)
        for enrolled in (False, True):
            with self.subTest(enrolled=enrolled):
                if enrolled:
                    self.wants_link.symlink_to(self.env['MOCK_SHELL_FILE'])
                self.base.write_text('prefer-no-csd\n')
                result = self.setup()
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn('Niri validation failed', result.stderr)
                self.assertEqual(self.wants_link.is_symlink(), enrolled)
                self.assertTrue(other.is_symlink())
                self.assertEqual((self.baseline.read_bytes(), self.wrapper.read_bytes()), previous)

    def test_setup_enrolls_with_a_config_edited_meanwhile(self):
        self.mock_systemd()
        self.mock_real_enrollment()
        self.base.write_text('prefer-no-csd\n')
        self.baseline_source.write_bytes(
            b'spawn-at-startup "qs" "-n" "-c" "atmosphera"\nspawn-at-startup "atmosphera"\n')
        self.assert_ok(self.generate('--systemd-route=no'))
        added = self.niri / 'added.kdl'
        added.write_text('hotkey-overlay { skip-at-startup; }\n')
        self.env.update(MOCK_RACED_FILE=str(self.base), MOCK_RACED_LINE='include "added.kdl"')
        log = self.record_validations()
        self.assert_ok(self.setup())
        self.assertTrue(self.wants_link.is_symlink())
        self.assertNotIn(b'spawn-at-startup', self.baseline.read_bytes())
        self.assertIn('skip-at-startup', log.read_text().split('VALIDATE')[-1])
        self.assert_valid()

    # Stands in for niri: whoever writes a config file does it while niri reads.
    # Each write is a shell command for one validation; "=" at the end repeats the
    # first one for good. The log has what was validated.
    def record_validations(self, *writes):
        tools = self.home / 'niri-bin'
        tools.mkdir(exist_ok=True)
        log, commands = self.home / 'validations', self.home / 'writes'
        log.write_text('')
        commands.write_text(''.join(line + '\n' for line in writes))
        niri = tools / 'niri'
        niri.write_text(f'''#!/bin/bash
[ "$1" = validate ] || exec "{REAL_NIRI}" "$@"
echo VALIDATE >> "{log}"
cat "{self.niri}"/*.kdl >> "{log}"
"{REAL_NIRI}" "$@"; code=$?
count=$(grep -c VALIDATE "{log}")
line=$(sed -n "${{count}}p" "{commands}")
if [ "$(tail -n 1 "{commands}")" = "=" ]; then line=$(head -n 1 "{commands}"); fi
case "$line" in "") ;; *) COUNT=$count WORKER=$PPID sh -c "$line" ;; esac
exit $code
''')
        niri.chmod(0o700)
        self.env['PATH'] = str(tools) + os.pathsep + self.env['PATH']
        return log

    def replace_input(self, content):
        """The way the shell publishes its input layer."""
        layer = self.niri / 'atmosphera-input.kdl'
        return f"printf '%s\\n' '{content}' > '{layer}.tmp' && mv -fT '{layer}.tmp' '{layer}'"

    def test_input_layer_written_during_validation_is_validated_too(self):
        self.base.write_text('prefer-no-csd\n')
        written = 'binds { Mod+F12 { spawn "true"; }; }'
        log = self.record_validations(self.replace_input(written))
        self.assert_ok(self.generate())
        validated = log.read_text().split('VALIDATE')[1:]
        self.assertEqual(len(validated), 2, 'one more validation, of the new content')
        self.assertNotIn(written, validated[0])
        self.assertIn(written, validated[1])
        self.assertEqual((self.niri / 'atmosphera-input.kdl').read_text(), written + '\n')
        self.assert_valid()

    def test_include_that_never_settles_is_reported(self):
        self.base.write_text('prefer-no-csd\n')
        self.assert_ok(self.generate())
        previous = self.baseline.read_bytes(), self.wrapper.read_bytes()
        self.baseline_source.write_text('hotkey-overlay { skip-at-startup; }\n')
        log = self.record_validations(f"echo // $COUNT > '{self.niri}/atmosphera-input.kdl'", '=')
        result = self.generate()
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn('Niri include changed during validation', result.stderr)
        attempts = log.read_text().count('VALIDATE')
        self.assertEqual(attempts, self.load_module().INPUT_ATTEMPTS)
        self.assertEqual((self.baseline.read_bytes(), self.wrapper.read_bytes()), previous)
        self.assertEqual((self.niri / 'atmosphera-input.kdl').read_text(), f'// {attempts}\n')

    def test_invalid_edit_during_validation_is_refused_and_kept(self):
        self.base.write_text('prefer-no-csd\n')
        self.assert_ok(self.generate())
        previous = self.wrapper.read_bytes()
        edited = 'prefer-no-csd\nno-such-option\n'
        self.record_validations(f"echo no-such-option >> '{self.base}'")
        result = self.generate()
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn('Niri validation failed', result.stderr)
        self.assertEqual((self.base.read_text(), self.wrapper.read_bytes()), (edited, previous))

    def test_file_read_halfway_through_a_write_is_read_again(self):
        whole = 'binds {\n    Mod+F12 { spawn "true"; }\n}\n'
        self.base.write_text('prefer-no-csd\n')
        snippet = self.snippets / 'mine.kdl'
        # Without the second flag nothing else would read the files once more.
        for file, flags in ((self.base, []), (snippet, ['--skip-invalid-snippets'])):
            with self.subTest(file=file.name):
                self.base.write_text('prefer-no-csd\n')
                snippet.write_text('// Mine\n')
                file.write_text('no-such-option\n')
                whole_file = self.home / 'whole.kdl'
                whole_file.write_text(whole)
                self.record_validations(f"cat '{whole_file}' > '{file}'")
                result = self.generate('--enabled-snippet=mine.kdl', *flags)
                self.assert_ok(result)
                self.assertNotIn('Skipped', result.stderr)
                self.assertIn('mine.kdl', self.wrapper.read_text())
                self.assert_valid()

    def test_result_of_an_earlier_validation_is_checked_again(self):
        # With an invalid snippet the last validation fails and an earlier one is
        # the result. The base changes between the two, first to something valid.
        driver = """
import importlib.util, os, sys
helper, base = sys.argv[1:3]
sys.path.insert(0, os.path.dirname(helper))
spec = importlib.util.spec_from_file_location('session_config', helper)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
validated, edits = module.validated_wrapper, ['// Edited', 'no-such-option']
def validate_then_edit(*args):
    result = validated(*args)
    if not args[-1] and edits:
        with open(base, 'a') as stream:
            stream.write(edits.pop(0) + '\\n')
    return result
module.validated_wrapper = validate_then_edit
import argparse
from pathlib import Path
try:
    module.generate(argparse.Namespace(
        directory=Path(sys.argv[3]), baseline=Path(sys.argv[4]), peer_pid=-1, environment='none', exclude_i18n=False,
        enabled_snippet=['broken.kdl'], saved_snippet=[], required_snippet=None, skip_invalid_snippets=True,
        recover=None, handoff=False, setup=False, systemd_route='no'))
except module.ConfigError as error:
    sys.exit(str(error))
"""
        self.base.write_text('prefer-no-csd\n')
        self.assert_ok(self.generate())
        previous = self.wrapper.read_bytes()
        (self.snippets / 'broken.kdl').write_text('no-such-option\n')
        self.baseline_source.write_text('// Newer\nprefer-no-csd\n')
        result = self.command('python3', '-B', '-c', driver, str(SOURCE / 'Scripts/python/src/niri/session-config.py'),
                              str(self.base), str(self.niri), str(self.baseline_source))
        self.assertIn('no-such-option', self.base.read_text(), 'the second edit never happened')
        self.assertNotEqual(result.returncode, 0, 'published with a config that niri refuses')
        self.assertIn('Niri validation failed', result.stderr)
        self.assertEqual((self.wrapper.read_bytes(), self.baseline.read_text()), (previous, 'prefer-no-csd\n'))

    def test_cancellation_during_validation_publishes_nothing(self):
        layer = self.niri / 'atmosphera-input.kdl'
        change = self.replace_input('// Changed')
        # The writer finishes first; niri then goes on until the worker ends it.
        stop = 'kill -TERM $WORKER; sleep 20'
        for changed in (False, True):
            for flags in ([], ['--enabled-snippet=mine.kdl', '--skip-invalid-snippets'], ['--handoff']):
                for fresh in (True, False):
                    with self.subTest(changed=changed, flags=flags, fresh=fresh):
                        for file in self.niri.iterdir():
                            file.unlink()
                        self.base.write_text('prefer-no-csd\n')
                        (self.snippets / 'mine.kdl').write_text('hotkey-overlay { skip-at-startup; }\n')
                        if not fresh:
                            self.baseline_source.write_text('prefer-no-csd\n')
                            self.assert_ok(self.generate())
                        self.baseline_source.write_text('// Newer\nprefer-no-csd\n')
                        generated = [file.read_bytes() if file.exists() else None for file in (self.baseline, self.wrapper)]
                        log = self.record_validations(f'{change}; {stop}' if changed else stop)
                        result = self.generate(*flags)
                        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                        self.assertIn('was stopped', result.stderr)
                        self.assertEqual(log.read_text().count('VALIDATE'), 1, 'validated again after the cancellation')
                        self.assertEqual([file.read_bytes() if file.exists() else None
                                          for file in (self.baseline, self.wrapper)], generated)
                        self.assertEqual(layer.read_text(), '// Changed\n' if changed else '')
                        self.assertNotIn('published', result.stdout)

    def test_cancelled_setup_withdraws_what_it_enrolled(self):
        # The signal waits during a setup, also while it validates once more.
        self.mock_systemd()
        self.mock_real_enrollment()
        self.base.write_text('prefer-no-csd\n')
        self.baseline_source.write_bytes(
            b'spawn-at-startup "qs" "-n" "-c" "atmosphera"\nspawn-at-startup "atmosphera"\n')
        self.assert_ok(self.generate('--systemd-route=no'))
        previous = self.baseline.read_bytes(), self.wrapper.read_bytes()
        self.env.update(MOCK_RACED_FILE=str(self.base), MOCK_RACED_LINE='// Edited')
        for change in ('', f"echo '// Edited again' >> '{self.base}'; "):
            with self.subTest(change=change):
                log = self.record_validations('', f'{change}kill -TERM $WORKER')
                result = self.setup()
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn('was stopped', result.stderr)
                self.assertEqual(log.read_text().count('VALIDATE'), 2)
                self.assertFalse(self.wants_link.is_symlink())
                self.assertEqual((self.baseline.read_bytes(), self.wrapper.read_bytes()), previous)

    def test_no_other_profile_relies_on_an_enrollment_that_can_be_withdrawn(self):
        # Another profile runs right after this setup created the shared link,
        # and before this setup fails and withdraws it.
        self.mock_systemd()
        self.mock_real_enrollment()
        self.base.write_text('prefer-no-csd\n')
        self.baseline_source.write_bytes(
            b'spawn-at-startup "qs" "-n" "-c" "atmosphera"\nspawn-at-startup "atmosphera"\n')
        self.assert_ok(self.generate('--systemd-route=no'))
        spawn = b'spawn-at-startup "atmosphera"\n'
        self.env['MOCK_RACED_FILE'] = str(self.base)
        helper = f"python3 -B '{SOURCE}/Scripts/python/src/niri/session-config.py' --baseline '{self.baseline_source}'"
        for name, command in (('setup', f"bash '{SOURCE}/Scripts/bash/atmosphera-niri-setup'"),
                              ('shell', f"{helper} --directory '{self.home}/other-shell/niri'")):
            with self.subTest(other=name):
                config = self.home / f'other-{name}'
                (config / 'niri').mkdir(parents=True)
                (config / 'niri/config.kdl').write_text('prefer-no-csd\n')
                output = self.home / f'{name}.log'
                self.base.write_text('prefer-no-csd\n')
                self.env['MOCK_ADOPTER'] = f"XDG_CONFIG_HOME='{config}' {command} > '{output}' 2>&1"
                self.assertNotEqual(self.setup().returncode, 0)
                self.assertFalse(self.wants_link.is_symlink())
                baseline = config / 'niri/atmosphera.kdl'
                self.assertTrue(not baseline.exists() or spawn in baseline.read_bytes(),
                                f'nothing starts the shell in the other profile: {output.read_text()}')
                self.assertIn('Another Atmosphera setup', output.read_text())

    # Runs the setup worker and interferes at one point: MOCK_EDIT is what a user
    # does to the files there, MOCK_END how the setup ends.
    SETUP_DRIVER = """
import os, runpy, signal, subprocess, sys
helper = sys.argv[1]
point, edit, end = (os.environ[key] for key in ('MOCK_POINT', 'MOCK_EDIT', 'MOCK_END'))
real_replace, real_run, done = os.replace, subprocess.run, []
def interfere(reached):
    if reached != point or done:
        return
    done.append(reached)
    if edit:
        real_run(['sh', '-c', edit], check=True)
    if end == 'fail':
        raise OSError('Injected failure')
    if end:
        os.kill(os.getpid(), getattr(signal, end))
def replace(source, target):
    name = os.path.basename(target)
    interfere('before ' + name)
    real_replace(source, target)
    interfere('after ' + name)
def run(command, *args, **kwargs):
    result = real_run(command, *args, **kwargs)
    if command[:3] == ['systemctl', '--user', 'add-wants']:
        interfere('enrolled')
    return result
os.replace, subprocess.run = replace, run
sys.path.insert(0, os.path.dirname(helper))
sys.argv = sys.argv[1:]
runpy.run_path(helper, run_name='__main__')
"""

    def start_niri(self, *args, **env):
        """A process that was started as niri would be; the next start is assumed to be the same."""
        script = self.home / 'niri'
        script.write_text('import time\nprint(flush=True)\ntime.sleep(600)\n')
        niri = subprocess.Popen([sys.executable, str(script), *map(str, args)], env=self.env | env, cwd=self.home,
                                stdout=subprocess.PIPE)
        self.addCleanup(niri.communicate)
        self.addCleanup(niri.kill)
        niri.stdout.readline()
        return str(niri.pid)

    def next_start(self, root):
        """What starts the shell when niri boots from this file: the link, or a spawn line it includes."""
        starts = {'systemd'} if self.wants_link.is_symlink() else set()
        pending, seen = [root], set()
        while pending:
            path = pending.pop()
            if path in seen or not path.exists():
                continue
            seen.add(path)
            lines = path.read_text().splitlines()
            if any(line.startswith('spawn-at-startup') for line in lines):
                starts.add('config')
            pending += [path.parent / json.loads(line.removeprefix('include '))
                        for line in lines if line.startswith('include ')]
        return starts

    def setup_worker(self, route, point='', edit='', end='', peer='-1'):
        self.env.update(MOCK_POINT=point, MOCK_EDIT=edit, MOCK_END=end)
        helper = str(SOURCE / 'Scripts/python/src/niri/session-config.py')
        return ['python3', '-B', '-c', self.SETUP_DRIVER, helper, '--directory', str(self.niri), '--baseline',
                str(self.baseline_source), '--systemd-route', route, '--setup', '--peer-pid', peer]

    def interrupted_setup(self, *args, **options):
        result = self.command(*self.setup_worker(*args, **options))
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def spawning_baseline(self):
        self.baseline_source.write_text(
            'prefer-no-csd\nspawn-at-startup "qs" "-n" "-c" "atmosphera"\nspawn-at-startup "atmosphera"\n')

    def test_interrupted_setup_leaves_one_way_to_start_the_shell(self):
        self.mock_systemd()
        self.mock_real_enrollment()
        self.base.write_text('prefer-no-csd\n')
        self.spawning_baseline()
        wrapper, baseline = self.wrapper, self.baseline
        edits = (
            (None, '', ''),
            (wrapper, '>>', '// Edited by the user'),
            (baseline, '>>', '// Edited by the user'),
            (wrapper, '>', 'include "config.kdl"'),  # Drops the baseline.
            (wrapper, '>>', 'spawn-at-startup "atmosphera" // Mine'),
            (wrapper, '>>', 'spawn-at-startup "atmosphera" /-"unused"'),
        )
        points = ('enrolled', 'before atmosphera.kdl', 'after atmosphera.kdl',
                  'before atmosphera-session.kdl', 'after atmosphera-session.kdl')
        every_end = ('fail', 'SIGTERM', 'SIGINT', 'SIGHUP')
        boots = (('option', wrapper, self.start_niri('--config', wrapper), every_end),
                 ('variable', wrapper, self.start_niri(NIRI_CONFIG=str(wrapper)), ('fail',)),
                 ('config.kdl', self.base, self.start_niri(), ('fail',)),
                 ('unknown', None, '-1', ('fail',)))
        cases = [(*boot[:3], end, point, *edit)
                 for boot in boots for end in boot[3] for point in points for edit in edits]
        for boot, root, peer, end, point, file, operator, line in cases:
            with self.subTest(boot=boot, point=point, file=file and file.name, edit=line, end=end):
                script = f"echo '{line}' {operator} '{file}'" if file else ''
                self.wants_link.unlink(missing_ok=True)
                for path in (wrapper, baseline):
                    path.unlink(missing_ok=True)
                # An earlier selection, so that setup replaces both files.
                self.assert_ok(self.generate('--systemd-route=no', self.candidate()))
                previous = wrapper.read_bytes(), baseline.read_bytes()
                self.calls.write_text('')
                result = self.interrupted_setup('enroll', point, script, end, peer)
                self.assertIn('add-wants', self.calls.read_text())
                # A replacement that is already under way still wins over an edit.
                if not file or (end != 'fail' and point == f'before {file.name}'):
                    self.assertEqual((wrapper.read_bytes(), baseline.read_bytes()), previous)
                    self.assertFalse(self.wants_link.is_symlink())
                    self.assertIn('is as it was before', result.stderr)
                    continue
                self.assertEqual(file.read_text().splitlines()[-1], line)
                self.assertIn('newer niri config was kept', result.stderr)
                self.assertNotIn('Traceback', result.stderr)
                if root:
                    self.assertEqual(len(self.next_start(root)), 1, f'{self.next_start(root)} {result.stderr}')
                    self.assertNotIn('twice', result.stderr)
                else:
                    self.assertTrue(self.wants_link.is_symlink())
                    self.assertIn('may start twice; run setup again', result.stderr)

    def test_failed_setup_keeps_the_link_when_the_config_is_unclear(self):
        self.mock_systemd()
        self.mock_real_enrollment()
        self.base.write_text('prefer-no-csd\n')
        self.spawning_baseline()
        peer = self.start_niri('--config', self.wrapper)
        for line in ('unfinished {', 'not-a-niri-option {}', 'spawn-sh-at-startup "atmosphera"'):
            with self.subTest(edit=line):
                self.wants_link.unlink(missing_ok=True)
                self.wrapper.unlink(missing_ok=True)
                self.assert_ok(self.generate('--systemd-route=no', self.candidate()))
                edit = f"printf '%s\\n' 'spawn-at-startup \"atmosphera\"' '{line}' > '{self.wrapper}'"
                if 'spawn' in line:
                    edit = f"echo '{line}' > '{self.wrapper}'"
                result = self.interrupted_setup('enroll', 'after atmosphera-session.kdl', edit, 'fail', peer)
                self.assertTrue(self.wants_link.is_symlink(), result.stderr)
                self.assertIn('may start twice; run setup again', result.stderr)

    def test_failed_setup_never_withdraws_an_earlier_enrollment(self):
        self.enrolled_setup()
        edits = ('', f"echo '// Edited by the user' >> '{self.wrapper}'",
                 f"echo 'spawn-at-startup \"atmosphera\" // Mine' >> '{self.wrapper}'")
        for boot, root, options in (('wrapper', self.wrapper, ('--config', self.wrapper)), ('config.kdl', self.base, ())):
            peer = self.start_niri(*options)
            for route in ('enroll', 'no'):
                for point in ('after atmosphera.kdl', 'after atmosphera-session.kdl'):
                    for script in edits:
                        for end in ('fail', 'SIGTERM', 'SIGINT'):
                            with self.subTest(boot=boot, route=route, point=point, edit=script[:24], end=end):
                                if not self.wants_link.is_symlink():
                                    self.wants_link.symlink_to(self.env['MOCK_SHELL_FILE'])
                                self.env['MOCK_NIRI_STATE'] = 'active'
                                for path in (self.wrapper, self.baseline):
                                    path.unlink(missing_ok=True)
                                self.assert_ok(self.generate('--systemd-route=yes', self.candidate()))
                                self.baseline.write_text('// Old\n' + self.baseline.read_text())
                                self.env['MOCK_NIRI_STATE'] = 'active' if route == 'enroll' else 'inactive'
                                result = self.interrupted_setup(route, point, script, end, peer)
                                starts = self.next_start(root)
                                self.assertIn('systemd', starts, result.stderr)
                                self.assertEqual('twice' in result.stderr, 'config' in starts, result.stderr)

    def lock_enrollment(self):
        lock = subprocess.Popen(['flock', str(Path(self.env['XDG_RUNTIME_DIR']) / 'atmosphera-niri-enrollment.lock'),
                                 'sh', '-c', 'echo held; read done'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(lambda: lock.poll() is None and lock.communicate('\n'))
        self.assertEqual(lock.stdout.readline(), 'held\n')
        return lock

    def test_switch_to_the_spawn_route_waits_for_another_setup(self):
        self.enrolled_setup()
        self.env['MOCK_NIRI_STATE'] = 'inactive'
        self.calls.write_text('')
        lock = self.lock_enrollment()
        with subprocess.Popen(self.setup_worker('no'), env=self.env, cwd=self.home, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as worker:
            self.assertIn('Spawn route', worker.stdout.readline())  # The config is published.
            time.sleep(1)
            self.assertTrue(self.wants_link.is_symlink())
            lock.communicate('\n')
            output, error = worker.communicate(timeout=30)
        self.assertEqual(worker.returncode, 0, output + error)
        self.assertFalse(self.wants_link.is_symlink(), error)
        self.assertNotIn('without the lock', self.calls.read_text())
        self.assertIn(b'spawn-at-startup', self.baseline.read_bytes())

    def test_switch_to_the_spawn_route_leaves_a_link_it_may_not_remove(self):
        self.enrolled_setup()
        peer = self.start_niri('--config', self.wrapper)
        started = Path(self.env['MOCK_NIRI_STARTED'])
        for case, edit in (('niri started under systemd', f"touch '{started}'"),
                           ('config edited', f"echo '// Edited by the user' >> '{self.wrapper}'"),
                           ('lock busy', '')):
            with self.subTest(case=case):
                started.unlink(missing_ok=True)
                self.wrapper.unlink()
                self.env['MOCK_NIRI_STATE'] = 'active'
                self.assert_ok(self.generate('--systemd-route=yes', self.candidate()))
                self.env['MOCK_NIRI_STATE'] = 'inactive'
                if case == 'lock busy':
                    self.lock_enrollment()
                result = self.command(*self.setup_worker('no', 'after atmosphera-session.kdl', edit, '', peer))
                self.assert_ok(result)
                self.assertEqual(self.next_start(self.wrapper), {'systemd', 'config'}, result.stderr)
                self.assertIn('may start twice; run setup again', result.stderr)

    def test_retirement_reports_a_wrapper_that_names_the_removed_file(self):
        self.base.write_text('prefer-no-csd\n')
        legacy = self.niri / 'atmosphera-i18n.kdl'
        for file in (None, self.wrapper, self.baseline):
            with self.subTest(edited=file and file.name):
                legacy.write_text('prefer-no-csd\n')
                self.assert_ok(self.generate())
                worker = self.open_handoff('--exclude-i18n')
                self.event(worker, 'published')
                if file:
                    with file.open('a') as stream:
                        stream.write('include "atmosphera-i18n.kdl"\n')
                legacy.unlink()
                output, error = worker.communicate('commit\n', timeout=30)
                self.assertEqual(worker.returncode, 0, output + error)
                self.assertEqual('"unapplied"' in output, file is not None, output + error)

    def test_invalid_baseline_retains_both_live_files(self):
        self.base.write_text('prefer-no-csd\n')
        self.assert_ok(self.generate())
        previous = self.baseline.read_bytes(), self.wrapper.read_bytes()
        self.baseline_source.write_text('nonexistent-baseline-option\n')
        result = self.generate()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('Niri validation failed', result.stderr)
        self.assertEqual((self.baseline.read_bytes(), self.wrapper.read_bytes()), previous)

    def test_valid_enabled_snippet_order_and_missing_id(self):
        self.base.write_text('prefer-no-csd\n')
        a = self.snippets / 'a.kdl'
        luch = self.snippets / 'luch-picker.kdl'
        a.write_text('prefer-no-csd\n')
        luch.write_text('layer-rule { match namespace="^luch-picker$"; background-effect { blur true; }; }\n')
        (self.niri / 'atmosphera-i18n.kdl').touch()
        (self.niri / 'atmosphera-shortcuts-macos.kdl').touch()
        self.assert_ok(self.generate('--environment', 'macos', '--enabled-snippet', luch.name,
                                     '--enabled-snippet', a.name, '--enabled-snippet', 'uninstalled.kdl'))
        self.assert_valid()
        self.assertEqual(self.wrapper.read_text().splitlines()[2:], [
            'include "config.kdl"', 'include "atmosphera.kdl"', f'include "{a}"', f'include "{luch}"',
            'include "atmosphera-i18n.kdl"', 'include "atmosphera-input.kdl"',
            'include "atmosphera-shortcuts-macos.kdl"',
        ])

    def test_invalid_and_recursive_snippets_cannot_replace_previous(self):
        self.base.write_text('prefer-no-csd\n')
        self.assert_ok(self.generate())
        previous = self.baseline.read_bytes(), self.wrapper.read_bytes()
        self.baseline_source.write_text('hotkey-overlay { skip-at-startup; }\n')
        bad = self.snippets / 'broken-test.kdl'
        for code, message in (
            ('not-a-niri-option {}\n', 'not-a-niri-option'),
            (f'include "{self.wrapper}" optional=true\n', 'An include points back'),
        ):
            with self.subTest(code=code):
                bad.write_text(code)
                result = self.generate('--enabled-snippet', bad.name)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn(message, result.stderr)
                self.assertEqual((self.baseline.read_bytes(), self.wrapper.read_bytes()), previous)

    def test_setup_reads_legacy_and_prefers_shards(self):
        self.base.write_text('prefer-no-csd\n')
        snippet = self.snippets / 'luch picker.kdl'
        snippet.write_text('prefer-no-csd\n')
        settings = self.snippets.parent
        macos = self.niri / 'atmosphera-shortcuts-macos.kdl'
        macos.touch()
        (settings / 'settings.json').write_text(json.dumps({
            'compositor': {'niri': {'enabledSnippets': [snippet.name]}},
            'bindings': {'environment': 'macos'},
        }))
        self.assert_ok(self.setup())
        self.assertIn(f'include "{snippet}"', self.wrapper.read_text())
        self.assertIn(macos.name, self.wrapper.read_text())
        (settings / 'settings').mkdir()
        (settings / 'settings/compositor.json').write_text('{"niri":{"enabledSnippets":[]}}')
        (settings / 'settings/bindings.json').write_text('{"environment":"none"}')
        self.assert_ok(self.setup())
        self.assertNotIn(snippet.name, self.wrapper.read_text())
        self.assertNotIn(macos.name, self.wrapper.read_text())
        self.assert_valid()

    def test_setup_follows_the_shell_settings_overrides(self):
        self.base.write_text('prefer-no-csd\n')
        for name in ('default.kdl', 'custom.kdl', 'legacy.kdl'):
            (self.snippets / name).write_text('prefer-no-csd\n')
        macos = self.niri / 'atmosphera-shortcuts-macos.kdl'
        macos.touch()

        def selection(name, environment):
            return {'compositor': {'niri': {'enabledSnippets': [name]}}, 'bindings': {'environment': environment},
                    'inputMethod': {'legacyI18nChecked': True}}

        (self.snippets.parent / 'settings.json').write_text(json.dumps(selection('default.kdl', 'none')))
        custom = self.home / "it's custom"
        (custom / 'settings').mkdir(parents=True)
        for section, values in selection('custom.kdl', 'macos').items():
            (custom / f'settings/{section}.json').write_text(json.dumps(values))
        legacy = self.home / 'legacy.json'
        legacy.write_text(json.dumps(selection('legacy.kdl', 'macos')))
        for overrides, expected, has_macos in (
                ({}, 'default.kdl', False),
                ({'ATMOSPHERA_CONFIG_DIR': str(custom)}, 'custom.kdl', True),
                ({'ATMOSPHERA_SETTINGS_FILE': str(legacy)}, 'legacy.kdl', True)):
            with self.subTest(overrides=overrides):
                self.env.update(overrides)
                self.wrapper.unlink(missing_ok=True)
                self.assert_ok(self.setup())
                wrapper = self.wrapper.read_text()
                self.assertEqual([name for name in ('default.kdl', 'custom.kdl', 'legacy.kdl') if name in wrapper], [expected])
                self.assertEqual(macos.name in wrapper, has_macos)
                self.assertFalse((self.niri / 'atmosphera-i18n.kdl').exists())
                self.assert_valid()
                for key in overrides:
                    del self.env[key]

    def test_link_to_shipped_template_becomes_a_private_copy(self):
        self.mock_systemd()
        self.wants_link.touch()
        self.base.write_text('include "atmosphera.kdl"\n')
        spawn = b'spawn-at-startup "atmosphera"\n'
        self.baseline_source.write_bytes(spawn)
        self.baseline.symlink_to(self.baseline_source)
        self.assert_ok(self.generate())
        self.assertEqual(self.baseline_source.read_bytes(), spawn)
        self.assertFalse(self.baseline.is_symlink())
        self.assertEqual(self.baseline.read_bytes(), b'')
        self.assert_valid()

    def test_runtime_only_enrollment_retains_the_fallback(self):
        self.mock_systemd()
        self.env['MOCK_RUNTIME_ONLY'] = 'yes'
        self.wants_link.touch()
        self.base.write_text('prefer-no-csd\n')
        spawn = b'spawn-at-startup "atmosphera"\n'
        self.baseline_source.write_bytes(spawn)
        self.assert_ok(self.generate())
        self.assertEqual(self.baseline.read_bytes(), spawn)

    def test_invalid_saved_snippet_does_not_block_ordinary_generation(self):
        self.base.write_text('prefer-no-csd\n')
        (self.snippets / 'bad.kdl').write_text('not-a-niri-option {}\n')
        valid = self.snippets / 'good.kdl'
        valid.write_text('prefer-no-csd\n')
        result = self.generate('--skip-invalid-snippets', '--enabled-snippet=bad.kdl',
                               '--enabled-snippet=good.kdl')
        self.assert_ok(result)
        self.assertIn('bad.kdl', result.stderr)
        self.assertIn(str(valid), self.wrapper.read_text())
        self.assertNotIn('bad.kdl', self.wrapper.read_text())
        self.assert_valid()
        before = self.wrapper.read_bytes()
        result = self.generate('--skip-invalid-snippets', '--enabled-snippet=bad.kdl',
                               '--required-snippet=bad.kdl')
        self.assertNotEqual(result.returncode, 0, result.stderr)
        self.assertIn('bad.kdl', result.stderr)
        self.assertEqual(self.wrapper.read_bytes(), before)
        self.base.write_text('not-a-niri-option {}\n')
        result = self.generate('--skip-invalid-snippets', '--enabled-snippet=bad.kdl')
        self.assertNotEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.wrapper.read_bytes(), before)

    def test_handoff_blocks_setup_and_only_restores_its_own_publication(self):
        self.base.write_text('prefer-no-csd\n')
        self.assert_ok(self.generate())
        previous = self.wrapper.read_bytes()
        snippet = self.snippets / 'candidate.kdl'
        snippet.write_text('prefer-no-csd\n')
        helper = SOURCE / 'Scripts/python/src/niri/session-config.py'
        for external_edit in (False, True):
            with self.subTest(external_edit=external_edit):
                with subprocess.Popen(['python3', '-B', str(helper), '--directory', str(self.niri),
                                       '--baseline', str(self.baseline_source), '--handoff',
                                       '--enabled-snippet=candidate.kdl'],
                                      env=self.env, cwd=self.home, text=True, stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE) as pending:
                    try:
                        self.assertEqual(json.loads(pending.stdout.readline())['event'], 'published')
                        self.assertIn(str(snippet), self.wrapper.read_text())
                        raced = self.setup()
                        self.assertNotEqual(raced.returncode, 0)
                        self.assertIn('Another Atmosphera operation', raced.stderr)
                        if external_edit:
                            self.wrapper.write_bytes(b'// Newer external publication\n')
                        output, error = pending.communicate('rollback\n', timeout=10)
                        if external_edit:
                            self.assertIn('changed', output + error)
                            self.assertEqual(self.wrapper.read_bytes(), b'// Newer external publication\n')
                        else:
                            self.assertEqual(self.wrapper.read_bytes(), previous)
                    finally:
                        if pending.poll() is None:
                            pending.kill()
                            pending.wait()

    def open_handoff(self, *args, driver=None):
        helper = str(SOURCE / 'Scripts/python/src/niri/session-config.py')
        command = ['python3', '-B', *(['-c', driver] if driver else []), helper, '--directory', str(self.niri),
                   '--baseline', str(self.baseline_source), '--handoff', *args]
        worker = subprocess.Popen(command, env=self.env, cwd=self.home, text=True, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(self.close_handoff, worker)
        return worker

    def close_handoff(self, worker):
        if worker.poll() is None:
            worker.kill()
        worker.communicate()

    def event(self, worker, expected):
        line = worker.stdout.readline()
        self.assertTrue(line, f'worker ended before {expected}')
        report = json.loads(line)
        self.assertEqual(report['event'], expected, report)
        return report

    def answer(self, worker, text):
        worker.stdin.write(text + '\n')
        worker.stdin.flush()

    def candidate(self):
        snippet = self.snippets / 'candidate.kdl'
        snippet.write_text('prefer-no-csd\n')
        return '--enabled-snippet=candidate.kdl'

    def test_committed_handoff_succeeds_and_keeps_newer_files(self):
        self.base.write_text('prefer-no-csd\n')
        self.assert_ok(self.generate())
        for file in (self.wrapper, self.baseline):
            with self.subTest(file=file.name):
                self.baseline_source.write_text(f'// For {file.name}\nprefer-no-csd\n')
                worker = self.open_handoff(self.candidate())
                self.event(worker, 'published')
                newer = b'// Newer external publication\n'
                file.write_bytes(newer)
                self.answer(worker, 'commit')
                output, error = worker.communicate(timeout=30)
                self.assertEqual(worker.returncode, 0, output + error)
                self.assertIn('preserved', output)
                self.assertEqual(file.read_bytes(), newer)

    def test_refused_handoff_keeps_a_newer_wrapper_with_its_baseline(self):
        self.base.write_text('prefer-no-csd\n')
        self.assert_ok(self.generate())
        self.baseline_source.write_text('hotkey-overlay { skip-at-startup; }\n')
        worker = self.open_handoff(self.candidate())
        self.event(worker, 'published')
        newer = self.wrapper.read_bytes() + b'// Edited by the user\n'
        self.wrapper.write_bytes(newer)
        output, error = worker.communicate('rollback\ndone\n', timeout=30)
        self.assertEqual(worker.returncode, 0, output + error)
        self.assertEqual(self.wrapper.read_bytes(), newer)
        self.assertEqual(self.baseline.read_bytes(), self.baseline_source.read_bytes(), output + error)
        self.assertIn('"hasWrapper": false', output)

    def test_rollback_without_a_prior_wrapper_offers_the_saved_selection(self):
        self.base.write_text('prefer-no-csd\n')
        saved = self.snippets / 'saved.kdl'
        saved.write_text('prefer-no-csd\n')
        for options, included in (((), False), (('--saved-snippet=saved.kdl',), True)):
            with self.subTest(options=options):
                self.wrapper.unlink(missing_ok=True)
                worker = self.open_handoff(self.candidate(), *options)
                self.event(worker, 'published')
                self.assertIn('candidate.kdl', self.wrapper.read_text())
                self.answer(worker, 'rollback')
                self.assertTrue(self.event(worker, 'restored')['hasWrapper'])
                wrapper = self.wrapper.read_text()
                self.assertNotIn('candidate.kdl', wrapper)
                self.assertEqual('saved.kdl' in wrapper, included)
                self.assert_valid()
                output, error = worker.communicate('done\n', timeout=30)
                self.assertEqual(worker.returncode, 0, output + error)

    def edit_during_handoff(self, file, kind):
        """Change a managed file as its user would; return where the edit is."""
        edit = b'// Edited by the user\nprefer-no-csd\n'
        target = file
        if kind == 'link':
            target = self.home / f'dotfiles-{file.name}'
            file.unlink()
            file.symlink_to(target)
        target.write_bytes(edit)
        return target, edit

    def test_refused_handoff_keeps_a_newer_baseline(self):
        self.base.write_text('prefer-no-csd\n')
        (self.snippets / 'saved.kdl').write_text('prefer-no-csd\n')
        legacy = self.niri / 'atmosphera-i18n.kdl'
        for replaced in (True, False):
            for kind in ('edit', 'link'):
                for case in ('first', 'prior', 'retiring'):
                    with self.subTest(replaced=replaced, kind=kind, case=case):
                        retiring = case == 'retiring'
                        self.baseline.unlink(missing_ok=True)
                        self.baseline_source.write_text('prefer-no-csd\n')
                        if retiring:
                            legacy.write_text('prefer-no-csd\n')
                        self.assert_ok(self.generate())
                        if replaced:
                            self.baseline_source.write_text('hotkey-overlay { skip-at-startup; }\n')
                        if case == 'first':
                            self.wrapper.unlink()
                        worker = self.open_handoff(self.candidate(), '--saved-snippet=saved.kdl',
                                                   *(['--exclude-i18n'] if retiring else []))
                        self.event(worker, 'published')
                        target, edit = self.edit_during_handoff(self.baseline, kind)
                        legacy.unlink(missing_ok=True)
                        output, error = worker.communicate('rollback\ndone\n', timeout=30)
                        self.assertEqual(target.read_bytes(), edit, output + error)
                        self.assertEqual(self.baseline.is_symlink(), kind == 'link')
                        self.assertEqual(worker.returncode, 0, output + error)
                        self.assertIn('preserved', output)
                        self.assertIn('"hasWrapper": true', output)
                        wrapper = self.wrapper.read_text()
                        self.assertIn('saved.kdl', wrapper)
                        self.assertNotIn('candidate.kdl', wrapper)
                        self.assert_valid()

    def test_retargeted_wrapper_is_not_reported_as_restored(self):
        self.base.write_text('prefer-no-csd\n')
        first, second = self.home / 'first.kdl', self.home / 'second.kdl'
        first.write_text('// First\n')
        self.wrapper.symlink_to(first)
        self.assert_ok(self.generate())
        worker = self.open_handoff(self.candidate())
        self.event(worker, 'published')
        second.write_text('// Second\n')
        self.wrapper.unlink()
        self.wrapper.symlink_to(second)
        self.answer(worker, 'rollback')
        self.event(worker, 'preserved')
        self.assertFalse(self.event(worker, 'restored')['hasWrapper'])
        worker.communicate('done\n', timeout=30)
        self.assertEqual(second.read_text(), '// Second\n')

    def test_link_retargeted_after_validation_is_not_followed(self):
        driver = """
import argparse, importlib.util, os, sys
from pathlib import Path
helper, directory, baseline, link, other = sys.argv[1:]
sys.path.insert(0, os.path.dirname(helper))
spec = importlib.util.spec_from_file_location('session_config', helper)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
publish = module.Publication.publish
def retarget_then_publish(self):
    os.unlink(link)
    os.symlink(other, link)
    publish(self)
module.Publication.publish = retarget_then_publish
module.generate(argparse.Namespace(
    directory=Path(directory), baseline=Path(baseline), peer_pid=-1, environment='none', exclude_i18n=False,
    enabled_snippet=['candidate.kdl'], saved_snippet=[], required_snippet=None, skip_invalid_snippets=False,
    recover=None, handoff=False, setup=False, systemd_route='no'))
"""
        self.base.write_text('prefer-no-csd\n')
        self.candidate()
        helper = str(SOURCE / 'Scripts/python/src/niri/session-config.py')
        for file in (self.baseline, self.wrapper):
            with self.subTest(file=file.name):
                inspected, other = self.home / f'inspected-{file.name}', self.home / f'other-{file.name}'
                inspected.write_text('// Inspected\n')
                other.write_text('// Edited by the user\n')
                file.unlink(missing_ok=True)
                file.symlink_to(inspected)
                result = self.command('python3', '-B', '-c', driver, helper, str(self.niri),
                                      str(self.baseline_source), str(file), str(other))
                self.assertEqual(file.readlink(), other, result.stdout + result.stderr)
                self.assertEqual(other.read_text(), '// Edited by the user\n')

    def test_recovery_replaces_only_the_lost_publication(self):
        self.base.write_text('prefer-no-csd\n')
        (self.snippets / 'saved.kdl').write_text('prefer-no-csd\n')
        for prior in (True, False):
            for lost in ('stopped', 'killed'):
                for file, kind in ((None, ''), (self.baseline, 'edit'), (self.baseline, 'link'),
                                   (self.wrapper, 'edit'), (self.wrapper, 'link')):
                    with self.subTest(prior=prior, lost=lost, file=file and file.name, kind=kind):
                        for path in (self.baseline, self.wrapper):
                            path.unlink(missing_ok=True)
                        self.baseline_source.write_text('prefer-no-csd\n')
                        if prior:
                            self.assert_ok(self.generate())
                        self.baseline_source.write_text('hotkey-overlay { skip-at-startup; }\n')
                        worker = self.open_handoff(self.candidate())
                        publication = self.event(worker, 'published').get('publication')
                        if file:
                            target, edit = self.edit_during_handoff(file, kind)
                        worker.terminate() if lost == 'stopped' else worker.kill()
                        worker.communicate(timeout=30)
                        recover = [f'--recover={json.dumps(publication)}'] if publication else []
                        result = self.generate('--enabled-snippet=saved.kdl', *recover)
                        if file:
                            self.assertEqual(target.read_bytes(), edit, result.stdout + result.stderr)
                            self.assertEqual(file.is_symlink(), kind == 'link')
                        if file == self.wrapper:
                            self.assertIn('the newer file was kept', result.stderr)
                            continue
                        self.assert_ok(result)
                        self.assertIn('saved.kdl', self.wrapper.read_text())
                        self.assertNotIn('candidate.kdl', self.wrapper.read_text())
                        if not file:
                            self.assertEqual(self.baseline.read_bytes(), self.baseline_source.read_bytes())
                        self.assert_valid()

    def test_cancellation_after_each_replacement_restores_own_files(self):
        # Stop the worker the moment a managed file has been replaced.
        driver = """
import os, runpy, signal, sys
helper, name = sys.argv[1], os.environ['STOP_AFTER']
real, stopped = os.replace, []
def replace(source, target):
    real(source, target)
    if os.path.basename(target) == name and not stopped:
        stopped.append(target)
        if os.environ.get('NEWER_FILE'):
            with open(os.environ['NEWER_FILE'], 'w') as stream:
                stream.write('// Newer external publication\\n')
        os.kill(os.getpid(), signal.SIGTERM)
os.replace = replace
sys.path.insert(0, os.path.dirname(helper))
sys.argv = sys.argv[1:]
runpy.run_path(helper, run_name='__main__')
"""
        self.base.write_text('prefer-no-csd\n')
        for prior in (True, False):
            for stop_after in (self.baseline, self.wrapper):
                for newer in (None, self.baseline):
                    with self.subTest(prior=prior, stop_after=stop_after.name, newer=newer):
                        for path in (self.baseline, self.wrapper):
                            path.unlink(missing_ok=True)
                        self.baseline_source.write_text('prefer-no-csd\n')
                        if prior:
                            self.assert_ok(self.generate())
                        previous = {path: path.read_bytes() if prior else None for path in (self.baseline, self.wrapper)}
                        self.baseline_source.write_text('hotkey-overlay { skip-at-startup; }\n')
                        self.env['STOP_AFTER'] = stop_after.name
                        self.env['NEWER_FILE'] = str(newer or '')
                        worker = self.open_handoff(self.candidate(), driver=driver)
                        output, error = worker.communicate(timeout=30)
                        self.assertNotEqual(worker.returncode, 0, output + error)
                        self.assertNotIn('"published"', output)
                        if newer:
                            self.assertEqual(newer.read_text(), '// Newer external publication\n')
                        for path in previous:
                            if newer and path in (newer, stop_after):
                                continue  # Both files are kept as they were at the stop.
                            current = path.read_bytes() if path.exists() else None
                            self.assertEqual(current, previous[path], f'{path.name}: {output}{error}')
                        self.assertEqual([path.name for path in self.niri.glob('.atmosphera-*.kdl')], [])

    def test_unanswered_retirement_never_restores_the_legacy_include(self):
        # The worker gives up while the caller's removal is still running.
        driver = """
import os, select, sys
helper = sys.argv[1]
real = select.select
select.select = lambda read, write, error, seconds=None: ([], [], []) if seconds == 60 else real(read, write, error, seconds)
import runpy
sys.path.insert(0, os.path.dirname(helper))
sys.argv = sys.argv[1:]
runpy.run_path(helper, run_name='__main__')
"""
        self.base.write_text('prefer-no-csd\n')
        legacy = self.niri / 'atmosphera-i18n.kdl'
        for prior in (True, False):
            with self.subTest(prior=prior):
                legacy.write_text('prefer-no-csd\n')
                self.wrapper.unlink(missing_ok=True)
                if prior:
                    self.assert_ok(self.generate())
                    self.assertIn(legacy.name, self.wrapper.read_text())
                worker = self.open_handoff('--exclude-i18n', driver=driver)
                output, error = worker.communicate(timeout=30)
                self.assertNotEqual(worker.returncode, 0, output + error)
                self.assertIn('ended before it was confirmed', output + error)
                self.assertNotIn(legacy.name, self.wrapper.read_text())
                legacy.unlink()  # The delayed removal finishes.
                self.assert_valid()

    def test_refused_retirement_composes_from_files_that_exist(self):
        self.base.write_text('prefer-no-csd\n')
        legacy = self.niri / 'atmosphera-i18n.kdl'
        for prior in (True, False):
            for removed in (True, False):
                with self.subTest(prior=prior, removed=removed):
                    legacy.write_text('prefer-no-csd\n')
                    self.wrapper.unlink(missing_ok=True)
                    if prior:
                        self.assert_ok(self.generate())
                    worker = self.open_handoff('--exclude-i18n')
                    self.event(worker, 'published')
                    self.assertNotIn(legacy.name, self.wrapper.read_text())
                    if removed:
                        legacy.unlink()
                    self.answer(worker, 'rollback')
                    self.assertTrue(self.event(worker, 'restored')['hasWrapper'])
                    self.assertEqual(legacy.name in self.wrapper.read_text(), not removed)
                    self.assert_valid()
                    worker.communicate('done\n', timeout=30)

    def test_first_install_and_rerun(self):
        self.base.write_text('hotkey-overlay { skip-at-startup; }\n')
        original_base = self.base.read_bytes()
        self.assert_ok(self.setup())
        self.assert_valid()
        generated = self.wrapper.read_bytes()
        self.assertIn(b'include "config.kdl"', generated)
        self.assert_ok(self.setup())
        self.assert_valid()
        self.assertEqual(generated, self.wrapper.read_bytes())
        self.assertEqual(original_base, self.base.read_bytes())

    def test_preserves_valid_user_edit(self):
        self.base.write_text('hotkey-overlay { skip-at-startup; }\n')
        self.assert_ok(self.setup())
        related = self.niri / 'user layer.kdl'
        related.write_text('prefer-no-csd\n')
        edited_base = b'include "user layer.kdl"\nhotkey-overlay { skip-at-startup; }\n'
        self.base.write_bytes(edited_base)
        self.assert_ok(self.setup())
        self.assert_valid()
        self.assertEqual(edited_base, self.base.read_bytes())
        self.assertEqual('prefer-no-csd\n', related.read_text())

    def test_rerun_does_not_reseed_retired_i18n(self):
        self.base.write_text('hotkey-overlay { skip-at-startup; }\n')
        self.assert_ok(self.setup())
        i18n = self.niri / 'atmosphera-i18n.kdl'
        migrated = self.wrapper.read_bytes().replace(b'include "atmosphera-i18n.kdl"\n', b'')
        i18n.unlink()
        self.wrapper.write_bytes(migrated)
        self.assert_ok(self.setup())
        self.assert_valid()
        self.assertFalse(i18n.exists())
        self.assertEqual(migrated, self.wrapper.read_bytes())

    def test_existing_input_migration_survives_wrapper_removal(self):
        self.base.write_text('prefer-no-csd\n')
        settings = self.niri.parent / 'atmosphera' / 'settings'
        settings.mkdir(parents=True)
        (settings / 'inputMethod.json').write_text('{"legacyI18nChecked":true}\n')
        self.assert_ok(self.setup())
        self.assert_valid()
        self.assertFalse((self.niri / 'atmosphera-i18n.kdl').exists())

    def test_invalid_first_install_leaves_no_generated_config(self):
        bad = b'MISSING-END {\n'
        self.base.write_bytes(bad)
        result = self.setup()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(result.stderr, 'validation failure was silent')
        self.assertFalse(self.wrapper.exists())
        self.assertEqual(bad, self.base.read_bytes())

    def test_rejects_invalid_edit_without_replacing_previous(self):
        self.base.write_text('hotkey-overlay { skip-at-startup; }\n')
        self.assert_ok(self.setup())
        previous = self.wrapper.read_bytes()
        inode = self.wrapper.stat().st_ino
        bad = b'include "atmosphera.kdl"\nnot-a-niri-option {}\n'
        self.base.write_bytes(bad)
        result = self.setup()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('Niri validation failed', result.stderr)
        self.assertEqual(previous, self.wrapper.read_bytes())
        self.assertEqual(inode, self.wrapper.stat().st_ino)
        self.assertEqual(bad, self.base.read_bytes())

    def test_rejects_indirect_optional_self_include_even_on_first_install(self):
        self.base.write_text('include "child.kdl"\n')
        (self.niri / 'child.kdl').write_text('include r"atmosphera-session.kdl" optional=true\n')
        self.assert_ok(self.command('niri', 'validate', '--config', str(self.base)))
        result = self.setup()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(result.stderr, 'cycle rejection was silent')
        self.assertFalse(self.wrapper.exists())

    def test_cr_separated_optional_include_is_rejected(self):
        self.base.write_bytes(b'prefer-no-csd\rinclude "atmosphera-session.kdl" optional=true\r')
        self.assert_ok(self.command('niri', 'validate', '--config', str(self.base)))
        result = self.setup()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(self.wrapper.exists())

    def test_unicode_escaped_delimiter_in_include_path(self):
        self.base.write_text('include "\\u{22}layer.kdl"\n')
        (self.niri / '"layer.kdl').write_text('prefer-no-csd\n')
        self.assert_ok(self.setup())
        self.assert_valid()

    def test_include_properties_before_path(self):
        self.base.write_text('include "optional"=true "user-layer.kdl"\n')
        self.assert_ok(self.command('niri', 'validate', '--config', str(self.base)))
        self.assert_ok(self.setup())
        self.assert_valid()
        previous = self.wrapper.read_bytes()
        self.base.write_text('include "optional"=true "atmosphera-session.kdl"\n')
        self.assertIn('An include points back', self.setup().stderr)
        self.assertEqual(self.wrapper.read_bytes(), previous)

    def test_preserves_symlinked_wrapper_and_validates_referent(self):
        self.base.write_text('prefer-no-csd\n')
        self.assert_ok(self.setup())
        referent = self.home / 'profile.kdl'
        self.wrapper.rename(referent)
        self.wrapper.symlink_to(referent)
        self.assert_ok(self.setup())
        self.assert_valid()
        self.assert_ok(self.command('niri', 'validate', '--config', str(referent)))
        self.assertEqual(self.wrapper.readlink(), referent)
        previous = referent.read_bytes()
        self.base.write_text('not-a-niri-option {}\n')
        self.assertIn('Niri validation failed', self.setup().stderr)
        self.assertEqual(self.wrapper.readlink(), referent)
        self.assertEqual(referent.read_bytes(), previous)

    def test_exclude_i18n_checks_all_managed_layers(self):
        self.base.write_text('prefer-no-csd\n')
        self.assert_ok(self.setup())
        previous = self.wrapper.read_bytes()
        self.baseline_source.write_text('include "atmosphera-i18n.kdl"\nprefer-no-csd\n')
        result = self.generate('--exclude-i18n')
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('still includes atmosphera-i18n.kdl', result.stderr)
        self.assertEqual(self.wrapper.read_bytes(), previous)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--work', required=True, type=Path)
    args = parser.parse_args()
    SOURCE = args.source.resolve()
    sys.path.insert(0, str(SOURCE / 'Scripts/python/src/niri'))
    WORK = args.work.resolve()
    WORK.mkdir(mode=0o700)
    REAL_NIRI = shutil.which('niri')
    unittest.main(argv=[__file__], verbosity=2)
