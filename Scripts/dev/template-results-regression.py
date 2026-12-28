#!/usr/bin/env python3
"""Results of theme templates and hooks, and the end of a generation's processes.

For a test guest only, with TMPDIR on disk. Order comes from pipes and exits, not from elapsed time.
"""

import itertools
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from workspace_guard import require_disk_backed_paths


ROOT = Path(__file__).resolve().parents[2]
THEMING = ROOT / 'Scripts/python/src/theming'
SCHEME = ROOT / 'Assets/ColorScheme/MacOS/MacOS.json'
sys.path.insert(0, str(THEMING))
from lib.hook_receipts import HookReceipts, content_digest, is_entry
from lib.renderer import TemplateRenderer


class Workspace(unittest.TestCase):
    def setUp(self):
        require_disk_backed_paths(os.environ.get('TMPDIR', ''))
        temporary = TemporaryDirectory(dir=os.environ['TMPDIR'])
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name).resolve()


class Results(Workspace):
    def generate(self, *arguments):
        return subprocess.run([sys.executable, '-B', str(THEMING / 'template-processor.py'), '--scheme', str(SCHEME),
                               '--hook-receipts', str(self.folder / 'cache/receipts.json'), *arguments],
                              cwd=self.folder, capture_output=True, text=True, timeout=60)

    def configure(self, **hooks):
        """One template per name, each with its post_hook, all from the same color."""
        (self.folder / 'in').write_text('{{colors.primary.default.hex}}')
        text = ''.join(f'[templates.{name}]\ninput_path = "in"\noutput_path = "{name}"\n'
                       + (f'post_hook = {json.dumps(hook)}\n' if hook else '') for name, hook in hooks.items())
        (self.folder / 'theme.toml').write_text(text)
        return '--config', 'theme.toml'

    def test_success(self):
        run = self.generate(*self.configure(app='cp app applied'))
        self.assertEqual((run.returncode, run.stderr), (0, ''))
        self.assertEqual((self.folder / 'applied').read_text(), (self.folder / 'app').read_text())

    def test_failed_hook_is_reported_and_the_others_still_run(self):
        run = self.generate(*self.configure(first='exit 7', second='cp second applied'))
        self.assertEqual(run.returncode, 4, run.stderr)
        self.assertIn('Template error: [first] post_hook ended with exit code 7', run.stderr)
        self.assertTrue((self.folder / 'applied').exists())

    def test_failed_templates_are_reported_and_the_others_still_run(self):
        arguments = self.configure(good='')
        (self.folder / 'broken').write_text('{{colors.no_such_color.default.hex}}')
        with (self.folder / 'theme.toml').open('a') as config:
            config.write('[templates.broken]\ninput_path = "broken"\noutput_path = "broken.out"\n'
                         '[templates.missing]\ninput_path = "nowhere"\noutput_path = "missing.out"\n'
                         '[templates.wrong]\ninput_path = 3\noutput_path = "wrong.out"\n'
                         '[templates.last]\ninput_path = "in"\noutput_path = "last"\n')
        run = self.generate(*arguments)
        self.assertEqual(run.returncode, 4, run.stderr)
        for text in ('no_such_color', 'nowhere', "'wrong'"):
            self.assertRegex(run.stderr, f'Template error: .*{text}')
        self.assertTrue((self.folder / 'good').exists() and (self.folder / 'last').exists())

    def test_unusable_config_is_reported(self):
        for text in ('[templates', None):
            with self.subTest(text=text):
                config = self.folder / 'theme.toml'
                config.unlink(missing_ok=True)
                if text:
                    config.write_text(text)
                run = self.generate('--config', 'theme.toml')
                self.assertEqual(run.returncode, 4)
                self.assertIn('Template error: ', run.stderr)

    def test_failed_render_argument_is_reported(self):
        self.configure()
        run = self.generate('-r', 'nowhere:out', '-r', 'nonsense', '-r', 'in:good')
        self.assertEqual(run.returncode, 4)
        self.assertEqual(run.stderr.count('Template error: '), 2, run.stderr)
        self.assertTrue((self.folder / 'good').exists())

    def test_only_a_hook_that_failed_runs_again_for_the_same_colors(self):
        arguments = self.configure(first='echo first >> runs; [ -e allowed ]', second='echo second >> runs')
        self.assertEqual(self.generate(*arguments).returncode, 4)
        self.assertEqual(self.generate(*arguments).returncode, 4)
        (self.folder / 'allowed').touch()
        self.assertEqual(self.generate(*arguments).returncode, 0)
        self.assertEqual(self.generate(*arguments).returncode, 0)
        self.assertEqual((self.folder / 'runs').read_text().split(), ['first', 'second', 'first', 'first'])

    def test_without_readable_receipts_every_hook_runs_again(self):
        arguments = self.configure(app='echo run >> runs')
        receipts = self.folder / 'cache/receipts.json'
        self.assertEqual(self.generate(*arguments).returncode, 0)
        good = receipts.read_text()
        for count, text in enumerate(('', '["app"]', '{"app": 1}', None), 2):
            with self.subTest(text=text):
                receipts.unlink()
                if text is not None:
                    receipts.write_text(text)
                self.assertEqual(self.generate(*arguments).returncode, 0)
                self.assertEqual((self.folder / 'runs').read_text().count('run'), count)
                self.assertEqual(receipts.read_text(), good)

    def test_an_output_stays_when_its_receipt_cannot_be_dropped(self):
        arguments = self.configure(app='echo run >> runs')
        self.assertEqual(self.generate(*arguments).returncode, 0)
        cache = self.folder / 'cache'
        for unreadable in (False, True):
            with self.subTest(unreadable=unreadable):
                (self.folder / 'app').write_text('old')
                (cache / 'receipts.json').chmod(0 if unreadable else 0o600)
                cache.chmod(0o500)
                try:
                    run = self.generate(*arguments)
                finally:
                    cache.chmod(0o700)
                    (cache / 'receipts.json').chmod(0o600)
                self.assertEqual(run.returncode, 4)
                self.assertRegex(run.stderr, 'Template error: .*Could not save theme hooks')
                self.assertEqual((self.folder / 'app').read_text(), 'old')
        self.assertEqual(self.generate(*arguments).returncode, 0)
        self.assertEqual((self.folder / 'runs').read_text().split(), ['run', 'run'])

    def test_no_later_template_writes_past_an_unsaved_receipt(self):
        arguments = self.configure(first='true', second='true')
        config = self.folder / 'theme.toml'
        config.write_text(config.read_text().replace('output_path = "second"', 'output_path = "first"'))
        self.assertEqual(self.generate(*arguments).returncode, 0)
        (self.folder / 'first').write_text('old')
        (self.folder / 'cache').chmod(0o500)
        try:
            run = self.generate(*arguments)
        finally:
            (self.folder / 'cache').chmod(0o700)
        self.assertEqual((run.returncode, run.stderr.count('Could not save')), (4, 2), run.stderr)
        self.assertEqual((self.folder / 'first').read_text(), 'old')

    def test_an_unsaved_receipt_holds_back_only_its_own_output(self):
        self.assertEqual(self.generate(*self.configure(known='echo known >> runs')).returncode, 0)
        (self.folder / 'known').write_text('old')
        arguments = self.configure(known='echo known >> runs', new='echo new >> runs', plain='')
        (self.folder / 'cache').chmod(0o500)
        try:
            run = self.generate(*arguments)
        finally:
            (self.folder / 'cache').chmod(0o700)
        self.assertEqual(run.returncode, 4)
        self.assertEqual((self.folder / 'known').read_text(), 'old')
        self.assertTrue((self.folder / 'new').exists() and (self.folder / 'plain').exists(), run.stderr)
        self.assertEqual((self.folder / 'runs').read_text().split(), ['known', 'new'])
        # What could not be recorded is done again.
        self.assertEqual(self.generate(*arguments).returncode, 0)
        self.assertEqual(self.generate(*arguments).returncode, 0)
        self.assertEqual((self.folder / 'runs').read_text().split(), ['known', 'new', 'known', 'new'])

    def test_a_receipt_is_for_the_content_of_the_output(self):
        arguments = self.configure(app='echo run >> runs')
        self.assertEqual(self.generate(*arguments).returncode, 0)
        # Another program writes what the next colors give, so this run finds the output unchanged.
        (self.folder / 'in').write_text('other {{colors.primary.default.hex}}')
        (self.folder / 'app').write_text('other ' + (self.folder / 'app').read_text())
        self.assertEqual(self.generate(*arguments).returncode, 0)
        self.assertEqual(self.generate(*arguments).returncode, 0)
        self.assertEqual((self.folder / 'runs').read_text().split(), ['run', 'run'])

    def test_a_receipt_belongs_to_the_template_and_its_hook(self):
        arguments = self.configure(first='echo first >> runs; [ -e allowed ]', second='echo second >> runs')
        config = self.folder / 'theme.toml'
        # Both templates write the same file; the one that succeeds must not settle the other.
        config.write_text(config.read_text().replace('output_path = "second"', 'output_path = "first"'))
        self.assertEqual(self.generate(*arguments).returncode, 4)
        (self.folder / 'allowed').touch()
        self.assertEqual(self.generate(*arguments).returncode, 0)
        self.assertEqual((self.folder / 'runs').read_text().split(), ['first', 'second', 'first'])
        config.write_text(config.read_text().replace('echo second', 'echo changed'))
        self.assertEqual(self.generate(*arguments).returncode, 0)
        self.assertEqual(self.generate(*arguments).returncode, 0)
        self.assertEqual((self.folder / 'runs').read_text().split(), ['first', 'second', 'first', 'changed'])

    def test_a_failed_new_hook_leaves_no_receipt_for_the_old_one(self):
        old = self.configure(app='echo old >> runs')
        self.assertEqual(self.generate(*old).returncode, 0)
        self.assertEqual(self.generate(*self.configure(app='echo new >> runs; exit 1')).returncode, 4)
        self.configure(app='echo old >> runs')
        self.assertEqual(self.generate(*old).returncode, 0)
        self.assertEqual(self.generate(*old).returncode, 0)
        self.assertEqual((self.folder / 'runs').read_text().split(), ['old', 'new', 'old'])

    def test_no_hook_runs_when_its_receipt_cannot_be_dropped(self):
        self.assertEqual(self.generate(*self.configure(app='echo old >> runs')).returncode, 0)
        changed = self.configure(app='echo new >> runs')
        (self.folder / 'cache').chmod(0o500)
        try:
            run = self.generate(*changed)
        finally:
            (self.folder / 'cache').chmod(0o700)
        self.assertEqual(run.returncode, 4)
        self.assertRegex(run.stderr, 'Template error: .*Could not save theme hooks')
        self.assertEqual((self.folder / 'runs').read_text().split(), ['old'])


class Interrupted(BaseException):
    """The generation was called off."""


class Receipts(Workspace):
    def open(self):
        """The receipts as the next run would find them."""
        return HookReceipts(self.folder / 'receipts.json')

    def run_shell(self, text, ending):
        """Render one template with the real renderer, up to this ending. Returns whether it wrote or ran the hook."""
        output = self.folder / 'output'
        acted = []

        def stop(*_):
            raise Interrupted

        def withdraw_and_stop(output):
            HookReceipts.withdraw_all(renderer.hook_receipts, output)
            stop()

        def run_hook(*_):
            acted.append('hook')
            (self.folder / 'app').write_text(text if ending == 'succeeded' else 'partial')
            return stop() if ending == 'interrupted' else ending == 'succeeded'

        renderer = TemplateRenderer({'dark': {}}, verbose=False, hook_receipts=self.open())
        renderer.run_hook = run_hook
        if ending == 'withdrawn':
            renderer.hook_receipts.withdraw_all = withdraw_and_stop
        elif ending == 'written':
            renderer.hook_receipts.withdraw = stop
        before = output.read_text() if output.exists() else None
        try:
            renderer.process_template('app', {'input_path': str(self.folder / text), 'output_path': str(output),
                                              'post_hook': 'hook'})
        except Interrupted:
            pass
        return bool(acted) or output.exists() and output.read_text() != before

    def test_hooks_that_failed_or_were_interrupted_run_again_in_every_order(self):
        """After any three events, a run that goes well leaves the app with its colors."""
        for text in 'AB':
            (self.folder / text).write_text(text)
        output, app = self.folder / 'output', self.folder / 'app'
        shell = ('withdrawn', 'written', 'interrupted', 'failed', 'succeeded')
        events = [*itertools.product(('shell',), 'AB', shell), *itertools.product(('other',), 'AB', ('failed', 'succeeded'))]
        for *before, last in itertools.product(events, events, events, 'AB'):
            for name in ('output', 'app', 'receipts.json'):
                (self.folder / name).unlink(missing_ok=True)
            put_back = False
            for who, text, ending in before:
                if who == 'shell':
                    acted = self.run_shell(text, ending)
                    put_back = put_back and not acted
                else:
                    output.write_text(text)
                    app.write_text(text if ending == 'succeeded' else 'partial')
                    put_back = True
            unchanged = output.exists() and output.read_text() == last
            self.run_shell(last, 'succeeded')
            # Another program that left the very content our receipt is for can't be noticed.
            if not (put_back and unchanged):
                self.assertEqual(app.read_text(), last, (*before, last))

    def test_withdrawing_keeps_other_templates_for_the_same_content_only(self):
        receipts = self.open()
        receipts.add('output', 'one', [None, '1'], 'A')
        receipts.add('output', 'two', [None, '2'], 'A')
        receipts.withdraw('output', 'one', 'A')
        self.assertTrue(self.open().owes('output', 'one', [None, '1'], 'A'))
        self.assertFalse(self.open().owes('output', 'two', [None, '2'], 'A'))
        self.assertTrue(self.open().owes('output', 'two', [None, '2'], 'B'))
        self.open().withdraw('output', 'one', 'B')
        self.assertTrue(self.open().owes('output', 'two', [None, '2'], 'A'))

    def test_entries_of_another_format_are_no_receipts(self):
        good = {'content': content_digest('A'), 'hooks': {'app': [None, 'hook']}}
        (self.folder / 'receipts.json').write_text(json.dumps({'output': good, 'old': {'app': [None, 'hook']}, 'odd': 1}))
        receipts = self.open()
        self.assertFalse(receipts.owes('output', 'app', [None, 'hook'], 'A'))
        for name in ('old', 'odd'):
            self.assertTrue(receipts.owes(name, 'app', [None, 'hook'], 'A'))
        self.assertFalse(is_entry({'content': 'x'}) or is_entry([]) or not is_entry(good))


class Runner(Workspace):
    """A generation as TemplateProcessor starts it."""

    def setUp(self):
        super().setUp()
        for name in ('ready', 'release'):
            os.mkfifo(self.folder / name)

    def start(self, script, mode='leave'):
        process = subprocess.Popen([sys.executable, '-ISB', str(ROOT / 'Scripts/python/command-group.py'), mode, 'sh', '-c', script],
                                   cwd=self.folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.stdin.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        return process

    def reach_reader(self):
        """The release pipe opened for writing, None if nobody reads it. Its reader waits until it is closed."""
        try:
            return os.open(self.folder / 'release', os.O_WRONLY | os.O_NONBLOCK)
        except OSError:
            return None

    def test_result_is_the_commands(self):
        for script, code in (('exit 0', 0), ('exit 4', 4), ('kill -KILL $$', 137)):
            with self.subTest(script=script):
                self.assertEqual(self.start(script).wait(timeout=30), code)

    def test_input_arrives_only_when_relayed(self):
        text = 'x' * 300000
        for mode, expected in (('relay', '300000'), ('leave', '0')):
            with self.subTest(mode=mode):
                process = self.start('head -c 300000 | wc -c', mode)
                if mode == 'relay':
                    process.stdin.write(text)
                    process.stdin.flush()
                self.assertEqual(process.stdout.read().strip(), expected)
                self.assertEqual(process.wait(timeout=30), 0)

    def test_called_off_generation_ends_with_its_descendants(self):
        hooks = {'plain': 'cat release', 'background': 'cat release & wait', 'orphan': '(cat release &) ; sleep 60',
                 'stubborn': "trap '' TERM; cat release; cat release", 'own group': 'timeout 1000 cat release | cat'}
        for (name, hook), how, mode in itertools.product(hooks.items(), ('stdin', 'signal', 'killed'), ('leave', 'relay')):
            with self.subTest(hook=name, how=how, mode=mode):
                process = self.start(f'(echo up > ready); {hook}', mode)
                (self.folder / 'ready').read_text()
                while (writer := self.reach_reader()) is None:
                    self.assertIsNone(process.poll())
                try:
                    if how == 'stdin':
                        process.stdin.close()
                    else:
                        process.send_signal(signal.SIGTERM if how == 'signal' else signal.SIGKILL)
                    if how == 'killed':
                        # As when the shell's own object for it goes away: its end comes unannounced.
                        process.wait(timeout=30)
                        process.stdin.close()
                        process.stdout.read()
                    else:
                        self.assertEqual(process.wait(timeout=30), 143)
                finally:
                    os.close(writer)
                self.assertIsNone(self.reach_reader())

    def test_finished_generation_keeps_what_a_hook_started(self):
        process = self.start('cat release > /dev/null 2>&1 &')
        self.assertEqual(process.wait(timeout=30), 0)
        # Opening for writing waits for the reader that was left running.
        (self.folder / 'release').write_text('go')


class Reload(Workspace):
    def apply(self, app, **variables):
        """Apply the theme with a reload command that always fails."""
        (self.folder / 'bin').mkdir(exist_ok=True)
        for name in ('hyprctl', 'swaymsg', 'scrollmsg', 'labwc', 'mmsg'):
            (self.folder / 'bin' / name).write_text('#!/bin/sh\nexit 9\n')
            (self.folder / 'bin' / name).chmod(0o755)
        config = self.folder / '.config/hypr/hyprland.conf'
        config.parent.mkdir(parents=True, exist_ok=True)
        config.touch()
        env = {name: value for name, value in os.environ.items()
               if name not in ('SWAYSOCK', 'SCROLLSOCK', 'LABWC_PID', 'HYPRLAND_INSTANCE_SIGNATURE', 'HYPRLAND_CONFIG')}
        env.update(HOME=str(self.folder), XDG_CONFIG_HOME=str(self.folder / '.config'), XDG_RUNTIME_DIR=str(self.folder),
                   PATH=f'{self.folder / "bin"}:{os.environ["PATH"]}', **variables)
        return subprocess.run(['bash', str(ROOT / 'Scripts/bash/template-apply.sh'), app], env=env,
                              capture_output=True, text=True, timeout=30).returncode

    def test_a_compositor_that_is_not_running_is_no_failure(self):
        for app in ('hyprland', 'sway', 'scroll', 'labwc', 'mango'):
            with self.subTest(app=app):
                self.assertEqual(self.apply(app), 0)

    def test_a_running_compositor_that_refuses_is_a_failure(self):
        path = self.folder / 'hypr/me/.socket.sock'
        path.parent.mkdir(parents=True)
        # A socket's path may be too long where TMPDIR is deep, a relative one is not.
        previous = os.open('.', os.O_RDONLY)
        os.chdir(path.parent)
        try:
            with socket.socket(socket.AF_UNIX) as listener:
                listener.bind(path.name)
        finally:
            os.fchdir(previous)
            os.close(previous)
        for app, variables in (('hyprland', {'HYPRLAND_INSTANCE_SIGNATURE': 'me'}), ('sway', {'SWAYSOCK': str(path)}),
                               ('scroll', {'SCROLLSOCK': str(path)}), ('labwc', {'LABWC_PID': str(os.getpid())})):
            with self.subTest(app=app):
                self.assertNotEqual(self.apply(app, **variables), 0)


if __name__ == '__main__':
    unittest.main()
