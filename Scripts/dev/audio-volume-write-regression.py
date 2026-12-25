#!/usr/bin/env python3
"""Exercise AudioService writes against a private PipeWire sink and source."""

import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
import wave

from fixture_profile import without_shell_overrides


SOURCE = Path(__file__).resolve().parents[2]
# A busy machine may answer late; this only ends a wait for something that never comes.
PATIENCE = 60


class AudioWrites(unittest.TestCase):
    def start(self, *args):
        path = self.root / (Path(args[0]).name + '.log')
        with path.open('wb') as output:
            process = subprocess.Popen(args, env=self.env, stdout=output, stderr=subprocess.STDOUT)
        self.addCleanup(self.stop, process)
        return process

    def stop(self, process):
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    def wait_for(self, predicate, condition):
        deadline = time.monotonic() + PATIENCE
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(0.04)
        logs = '\n'.join(log.read_text()[-1000:] for log in self.root.glob('*.log'))
        graph = subprocess.run(['/usr/bin/wpctl', 'status', '-n'], env=self.env,
                               capture_output=True, text=True, timeout=4)
        self.fail(f'{condition}: {getattr(self, "last_state", {})}\n{graph.stdout[-1200:]}\n{logs}')

    def call(self, *args):
        result = subprocess.run(['qs', '--no-color', 'ipc', '-p', self.probe, 'call', 'audioWriteTest', *map(str, args)],
                                env=self.env, capture_output=True, text=True, timeout=PATIENCE)
        return result.stdout.strip() if result.returncode == 0 else ''

    def state(self):
        reply = self.call('state')
        if reply in ('', 'Target not found.'):
            return {}
        try:
            self.last_state = json.loads(reply)
            return self.last_state
        except ValueError:
            self.fail(f'Unexpected IPC result: {reply!r}\n{(self.root / "qs.log").read_text()[-1800:]}')

    def level(self, device):
        result = subprocess.run(['/usr/bin/wpctl', 'get-volume', str(device)], env=self.env,
                                capture_output=True, text=True, check=True, timeout=4)
        return float(result.stdout.split()[1])

    def node(self, name):
        result = subprocess.run(['pw-dump'], env=self.env, capture_output=True, text=True, check=True, timeout=4)
        for item in json.loads(result.stdout):
            if item.get('info', {}).get('props', {}).get('node.name') == name:
                return item['id']
        self.fail(f'private audio node {name} was not published')

    def set_default(self, node):
        subprocess.run(['/usr/bin/wpctl', 'set-default', str(node)], env=self.env,
                       capture_output=True, check=True, timeout=4)

    def setUp(self):
        self.root = root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shell = root / 'shell'
        shutil.copytree(SOURCE, shell, symlinks=True,
                        ignore=shutil.ignore_patterns('.git', '.envrc', '.qmlls.ini', '__pycache__'))
        self.probe = shell / 'audio-volume-write.qml'
        self.probe.write_text((SOURCE / 'Scripts/dev/fixtures/audio-volume-write.qml').read_text())
        if 'stalled' not in self._testMethodName:
            # A write held by a test must outlast every wait for something else.
            limits = 0
            for file in (shell / 'Services/Media').glob('Wpctl*.qml'):
                text = file.read_text()
                limits += text.count('limit: 5000')
                file.write_text(text.replace('limit: 5000', f'limit: {PATIENCE * 20 * 1000}'))
            self.assertEqual(limits, 2, 'the limits of wpctl changed; review this fixture')
        for name in ('home', 'run', 'cache', 'state', 'data', 'config/atmosphera', 'bin'):
            (root / name).mkdir(parents=True, mode=0o700)
        settings = json.loads((SOURCE / 'Configs/defaults.json').read_text())
        settings['audio']['volumeFeedback'] = False
        (root / 'config/atmosphera/settings.json').write_text(json.dumps(settings))
        display = Path(os.environ.get('WAYLAND_DISPLAY', 'wayland-0'))
        if not display.is_absolute():
            display = Path(os.environ['XDG_RUNTIME_DIR']) / display
        address = f'unix:path={root}/run/bus'
        self.env = dict(without_shell_overrides(), HOME=str(root / 'home'), XDG_RUNTIME_DIR=str(root / 'run'),
                        XDG_CONFIG_HOME=str(root / 'config'), XDG_CACHE_HOME=str(root / 'cache'),
                        XDG_STATE_HOME=str(root / 'state'), XDG_DATA_HOME=str(root / 'data'),
                        DBUS_SESSION_BUS_ADDRESS=address, DBUS_SYSTEM_BUS_ADDRESS=f'unix:path={root}/no-system-bus',
                        PIPEWIRE_RUNTIME_DIR=str(root / 'run'), PIPEWIRE_REMOTE='pipewire-0',
                        PATH=f'{root}/bin:{os.environ["PATH"]}', WAYLAND_DISPLAY=str(display),
                        QT_QPA_PLATFORM='wayland', AUDIO_TEST_STATE=str(root))
        wrapper = root / 'bin/wpctl'
        wrapper.write_text(
            '#!/bin/sh\n'
            'printf "%s\\n" "$*" >> "$AUDIO_TEST_STATE/calls"\n'
            'if [ "$1" = set-volume ] && [ -f "$AUDIO_TEST_STATE/stall" ]; then\n'
            '  rm "$AUDIO_TEST_STATE/stall"\n'
            '  echo $$ > "$AUDIO_TEST_STATE/stalled"\n'
            '  exec sleep 600\n'
            'fi\n'
            'if [ "$*" = "$(cat "$AUDIO_TEST_STATE/linger" 2>/dev/null)" ]; then\n'
            '  rm "$AUDIO_TEST_STATE/linger"\n'
            '  /usr/bin/wpctl "$@"\n'
            '  while :; do sleep 0.03; done\n'
            'fi\n'
            'if [ "$1" = get-volume ] && [ -f "$AUDIO_TEST_STATE/hold" ]; then\n'
            '  rm "$AUDIO_TEST_STATE/hold"\n'
            '  value=$(/usr/bin/wpctl "$@") || exit $?\n'
            '  touch "$AUDIO_TEST_STATE/captured"\n'
            '  while [ ! -e "$AUDIO_TEST_STATE/resume" ]; do sleep 0.03; done\n'
            '  printf "%s\\n" "$value"\n'
            'else\n'
            '  pattern=$(cat "$AUDIO_TEST_STATE/hold-write" 2>/dev/null)\n'
            '  if [ "$1" = "$pattern" ] || [ "$1 $3" = "$pattern" ]; then\n'
            '    touch "$AUDIO_TEST_STATE/write-held"\n'
            '    while [ ! -e "$AUDIO_TEST_STATE/write-resume" ]; do sleep 0.03; done\n'
            '    if [ -f "$AUDIO_TEST_STATE/refuse" ]; then exit 1; fi\n'
            '  fi\n'
            '  exec /usr/bin/wpctl "$@"\n'
            'fi\n')
        wrapper.chmod(0o700)
        config = root / 'pipewire.conf'
        base = (SOURCE / 'Scripts/dev/fixtures/filechooser-pipewire.conf').read_text()
        config.write_text(base.rstrip().removesuffix(']') + '''
    { factory = adapter args = {
        factory.name = support.null-audio-sink
        node.name = audio-test-source
        media.class = Audio/Source
        audio.position = [ FL FR ]
        adapter.auto-port-config = { mode = dsp monitor = true position = preserve }
    } }
    { factory = adapter args = {
        factory.name = support.null-audio-sink
        node.name = audio-test-second-source
        media.class = Audio/Source
        audio.position = [ FL FR ]
        adapter.auto-port-config = { mode = dsp monitor = true position = preserve }
    } }
    { factory = adapter args = {
        factory.name = support.null-audio-sink
        node.name = audio-test-second-sink
        media.class = Audio/Sink
        audio.position = [ FL FR ]
        adapter.auto-port-config = { mode = dsp position = preserve }
    } }
]
''')
        self.start('dbus-daemon', '--session', '--nofork', f'--address={address}')
        self.start('pipewire', '-c', str(config))
        self.wait_for(lambda: all((root / 'run' / name).exists() for name in ('pipewire-0', 'bus')),
                      'private PipeWire and session bus')
        self.start('wireplumber', '--profile=policy')
        self.start('qs', '--no-color', '-p', str(self.probe))
        self.addCleanup((root / 'resume').touch)
        self.addCleanup((root / 'write-resume').touch)
        self.wait_for(lambda: (state := self.state()).get('available') and state['sink'] >= 0, 'ready sink')
        sink, second_sink = self.node('filechooser-null'), self.node('audio-test-second-sink')
        source = self.node('audio-test-source')
        self.devices = sink, second_sink, source
        self.set_default(sink)
        self.set_default(source)
        self.wait_for(lambda: (state := self.state()).get('source') == source and state['sink'] == sink,
                      'selected fixtures are the default devices')
        self.call('setOutput', sink, 0.3)
        self.wait_for(lambda: self.level(sink) == 0.3 and not self.state()['outputBusy'], 'initial output write')

    def hold(self, command):
        """Every wpctl `command`, like "set-mute" or "set-mute 0", from now on waits until release()."""
        (self.root / 'hold-write').write_text(command)

    def linger(self, *args):
        """The next such wpctl command takes effect but does not end by itself."""
        (self.root / 'linger').write_text(' '.join(map(str, args)))

    def release(self):
        (self.root / 'write-resume').touch()

    def set_outside(self, *args):
        """Another program's change, which the shell didn't ask for."""
        subprocess.run(['/usr/bin/wpctl', *map(str, args)], env=self.env, capture_output=True, check=True, timeout=PATIENCE)

    def calls(self):
        return (self.root / 'calls').read_text()

    def reads(self, device):
        return (self.root / 'calls').read_text().splitlines().count(f'get-volume {device}')

    def muted(self, device):
        result = subprocess.run(['/usr/bin/wpctl', 'get-volume', str(device)], env=self.env,
                                capture_output=True, text=True, check=True, timeout=4)
        return 'MUTED' in result.stdout

    def test_node_target_readback_and_failed_launch(self):
        root = self.root
        sink, second_sink, source = self.devices
        (root / 'hold').touch()
        self.call('refreshOutput')
        self.wait_for(lambda: (root / 'captured').exists(), 'prior volume read captured')
        position = len(self.state()['changes'])
        self.call('setOutput', sink, 0.64)
        self.wait_for(lambda: self.level(sink) == 0.64 and not self.state()['outputBusy'], 'targeted output write')
        read_count = self.reads(sink)
        (root / 'resume').touch()
        self.wait_for(lambda: self.reads(sink) > read_count,
                      'fresh output read after discarding old capture')
        self.assertNotIn(0.3, self.state()['changes'][position:])
        self.call('setInput', source, 0.71)
        self.wait_for(lambda: self.level(source) == 0.71 and not self.state()['inputBusy'], 'targeted input write')
        self.assertIn(f'set-volume {sink} 64%', (root / 'calls').read_text())
        self.assertIn(f'set-volume {source} 71%', (root / 'calls').read_text())

        # Without a working wpctl the change still arrives, through PipeWire.
        wrapper = root / 'bin/wpctl'
        working = wrapper.read_text()
        wrapper.write_text('#!/missing-audio-test-interpreter\n')
        self.call('setOutput', sink, 0.75)
        self.wait_for(lambda: self.level(sink) == 0.75 and not self.state()['outputBusy'], 'failed output launch')
        self.call('setInput', source, 0.63)
        self.wait_for(lambda: self.level(source) == 0.63 and not self.state()['inputBusy'], 'failed input launch')
        self.assertIn('Process failed to start', (root / 'qs.log').read_text())
        wrapper.write_text(working)
        self.call('setOutput', sink, 0.52)
        self.wait_for(lambda: self.level(sink) == 0.52, 'next output write after launch failure')
        self.call('setInput', source, 0.59)
        self.wait_for(lambda: self.level(source) == 0.59, 'next input write after launch failure')

        other_level = self.level(second_sink)
        self.hold('set-volume')
        self.call('setOutput', sink, 0.48)
        self.wait_for(lambda: (root / 'write-held').exists(), 'write held before the backend resolves the target')
        self.set_default(second_sink)
        self.wait_for(lambda: self.state()['sink'] == second_sink, 'default changed during an admitted write')
        (root / 'write-resume').touch()
        self.wait_for(lambda: self.level(sink) == 0.48 and not self.state()['outputBusy'], 'admitted write stayed on its original node')
        self.assertEqual(self.level(second_sink), other_level)

    def test_changes_made_during_a_write_are_delivered(self):
        sink = self.devices[0]
        self.hold('set-volume')
        self.call('setOutput', sink, 0.4)
        self.wait_for(lambda: (self.root / 'write-held').exists(), 'first write held')
        for level in (0.5, 0.6, 0.7):
            self.assertEqual(self.call('setDefaultOutput', level), 'true')
        self.call('increaseOutput')
        self.assertEqual(self.call('muteOutput', 'true'), 'true')
        wanted = self.state()['volume']
        self.assertGreater(wanted, 0.7)
        (self.root / 'write-resume').touch()
        self.wait_for(lambda: self.level(sink) == round(wanted, 2) and self.muted(sink)
                      and not self.state()['outputBusy'], 'newest volume and mute reached the device')
        # What was replaced while waiting is not played through.
        self.assertNotIn(f'set-volume {sink} 50%', (self.root / 'calls').read_text())
        self.assertNotIn(f'set-volume {sink} 60%', (self.root / 'calls').read_text())

    def switch_with_a_change_waiting(self, setter, kind, shown, first, second):
        """Change `first` behind a slow write, make `second` the default and change that too."""
        self.set_default(first)
        self.wait_for(lambda: self.state()[kind] == first, f'first {kind} is the default')
        untouched, before = self.level(second), self.level(first)
        self.hold('set-volume')
        self.assertEqual(self.call(setter, first, 0.4), 'true')
        self.wait_for(lambda: (self.root / 'write-held').exists(), 'slow write held')
        self.assertEqual(self.call(setter, first, 0.5), 'true')
        self.set_default(second)
        self.wait_for(lambda: (state := self.state())[kind] == second and state[shown] == untouched,
                      f'the new {kind} shows its own volume')
        self.set_default(first)
        self.wait_for(lambda: (state := self.state())[kind] == first and state[shown] == 0.5,
                      f'the first {kind} shows its accepted change again')
        self.set_default(second)
        self.wait_for(lambda: self.state()[kind] == second, f'second {kind} is the default')
        self.assertEqual(self.call(setter, second, 0.6), 'true')
        self.assertEqual(self.level(first), before, 'the change was not waiting')
        self.release()
        self.wait_for(lambda: self.level(first) == 0.5, f'the change reached the first {kind}')
        self.wait_for(lambda: self.level(second) == 0.6 and self.state()[shown] == 0.6,
                      f'the second {kind} got its own change')
        self.assertNotIn(f'set-volume {second} 50%', self.calls())
        self.assertNotRegex(self.calls(), 'set-(mute|volume) @DEFAULT')

    def test_a_waiting_change_reaches_the_input_it_was_made_for(self):
        self.switch_with_a_change_waiting('setInput', 'source', 'inputVolume',
                                          self.devices[2], self.node('audio-test-second-source'))

    def test_a_waiting_change_reaches_the_output_it_was_made_for(self):
        self.switch_with_a_change_waiting('setOutput', 'sink', 'volume', *self.devices[:2])

    def test_a_change_for_a_removed_device_goes_nowhere_else(self):
        sink, second_sink, _source = self.devices
        self.hold('set-volume')
        self.call('setOutput', sink, 0.4)
        self.wait_for(lambda: (self.root / 'write-held').exists(), 'slow write held')
        self.assertEqual(self.call('setOutput', sink, 0.9), 'true')
        subprocess.run(['pw-cli', 'destroy', str(sink)], env=self.env, capture_output=True, check=True, timeout=PATIENCE)
        self.set_default(second_sink)
        self.wait_for(lambda: self.state()['sink'] == second_sink, 'the other output took over')
        self.assertEqual(self.call('setOutput', second_sink, 0.6), 'true')
        self.release()
        self.wait_for(lambda: self.level(second_sink) == 0.6 and not self.state()['outputBusy'], 'later change delivered')
        self.assertNotIn(' 90%', self.calls())
        self.assertIn('device went away before its change was made', (self.root / 'qs.log').read_text())

    def test_a_mute_goes_before_the_volume_write_that_is_running(self):
        source = self.devices[2]
        self.hold('set-volume')
        self.assertEqual(self.call('setInput', source, 0.4), 'true')
        self.wait_for(lambda: (self.root / 'write-held').exists(), 'volume write held')
        self.assertEqual(self.call('muteInput', 'true'), 'true')
        # Nothing lets a volume write end before release().
        self.wait_for(lambda: self.muted(source), 'the mute arrived while the volume write was held')
        self.assertNotEqual(self.level(source), 0.4)
        self.assertEqual((self.state()['inputVolume'], self.state()['inputMuted']), (0.4, True))
        self.release()
        self.wait_for(lambda: self.level(source) == 0.4 and not self.state()['inputBusy'], 'the rest of the volume change')
        self.assertTrue(self.muted(source))
        self.assertEqual(self.call('setInput', source, 0.7), 'true')
        self.wait_for(lambda: self.level(source) == 0.7 and not self.muted(source), 'a later volume change unmutes')

    def test_a_mute_goes_before_the_volume_write_of_another_input(self):
        first, second = self.devices[2], self.node('audio-test-second-source')
        untouched = self.level(second)
        self.set_outside('set-mute', first, 1)
        self.hold('set-volume')
        self.assertEqual(self.call('setInput', first, 0.4), 'true')
        self.wait_for(lambda: (self.root / 'write-held').exists(), 'volume write held')
        self.wait_for(lambda: not self.muted(first), 'the unmute arrived')
        # What is still on its way to `first` must not undo this.
        self.set_outside('set-mute', first, 1)
        self.set_default(second)
        self.wait_for(lambda: self.state()['source'] == second, 'second input is the default')
        self.assertEqual(self.call('muteInput', 'true'), 'true')
        self.wait_for(lambda: self.muted(second), 'the mute arrived while the volume write was held')
        self.release()
        self.wait_for(lambda: self.level(first) == 0.4, 'the rest of the first input\'s change')
        self.assertEqual((self.muted(first), self.muted(second), self.level(second)), (True, True, untouched))

    def test_an_outside_mute_survives_a_stalled_volume_step(self):
        source = self.devices[2]
        self.set_outside('set-mute', source, 1)
        self.hold('set-volume')
        self.assertEqual(self.call('setInput', source, 0.4), 'true')
        self.wait_for(lambda: (self.root / 'write-held').exists() and not self.muted(source), 'unmute arrived, volume stalled')
        self.set_outside('set-mute', source, 1)
        self.wait_for(lambda: self.level(source) == 0.4 and not self.state()['inputBusy'],
                      'the volume arrived through PipeWire after the timeout')
        self.assertTrue(self.muted(source), 'the outside mute was undone')
        self.wait_for(lambda: self.state()['inputMuted'], 'the outside mute is shown')

    def unnamed(self):
        return json.loads(self.call('unnamedState'))

    def test_a_change_without_a_node_finishes_on_the_node_named_later(self):
        source = self.devices[2]
        self.set_outside('set-mute', source, 1)
        self.hold('set-mute')
        self.assertEqual(self.call('setUnnamed', 0.4), 'true')
        self.wait_for(lambda: (self.root / 'write-held').exists(), 'unmute held')
        self.call('nameDevice')
        self.release()
        self.wait_for(lambda: not self.muted(source) and self.level(source) == 0.4, 'unmute and volume arrived')
        self.wait_for(lambda: self.unnamed() == {'level': {'volume': 0.4, 'muted': False}, 'busy': False}, 'shown')

    def test_a_change_without_a_node_never_moves_to_another_default(self):
        source, second = self.devices[2], self.node('audio-test-second-source')
        for device in (source, second):
            self.set_outside('set-mute', device, 1)
        untouched = self.level(second)
        self.assertEqual(self.call('setUnnamed', 0.4), 'true')
        self.wait_for(lambda: not self.muted(source) and self.level(source) == 0.4, 'sent to the default at once')
        self.set_default(second)
        self.wait_for(lambda: self.state()['source'] == second, 'second input is the default')
        self.call('nameDevice')
        self.wait_for(lambda: self.unnamed() == {'level': {'volume': untouched, 'muted': True}, 'busy': False},
                      'the new default shows its own state')
        self.assertEqual((self.level(second), self.muted(second)), (untouched, True))

    def test_a_mute_without_a_node_is_sent_while_another_write_runs(self):
        source = self.devices[2]
        self.hold('set-mute 0')
        self.assertEqual(self.call('setUnnamed', 0.4), 'true')
        self.wait_for(lambda: (self.root / 'write-held').exists(), 'unmute held')
        self.assertEqual(self.call('setUnnamed', 0.5), 'false')
        self.assertEqual(self.call('muteUnnamed', 'true'), 'true')
        self.wait_for(lambda: self.muted(source), 'the mute arrived while the unmute was held')
        self.release()
        self.wait_for(lambda: self.unnamed() == {'level': {'volume': 0.4, 'muted': True}, 'busy': False}, 'shown')

    def test_a_volume_change_does_not_cancel_a_mute_on_its_way(self):
        source = self.devices[2]
        self.hold('set-mute')
        self.assertEqual(self.call('muteInput', 'true'), 'true')
        self.wait_for(lambda: (self.root / 'write-held').exists(), 'mute held')
        self.assertEqual(self.call('setInput', source, 0.6), 'true')
        self.assertEqual((self.state()['inputVolume'], self.state()['inputMuted']), (0.6, True))
        self.release()
        self.wait_for(lambda: self.level(source) == 0.6 and not self.state()['inputBusy'], 'volume arrived')
        self.wait_for(lambda: self.muted(source), 'and the mute was not undone')
        self.assertNotIn(f'set-mute {source} 0', self.calls())

    def test_a_stopped_unmute_is_not_sent_again(self):
        first, second = self.devices[2], self.node('audio-test-second-source')
        self.set_outside('set-mute', first, 1)
        self.wait_for(lambda: self.state()['inputMuted'], 'muted input shown')
        self.linger('set-mute', first, 0)
        self.assertEqual(self.call('muteInput', 'false'), 'true')
        self.wait_for(lambda: not self.muted(first), 'the unmute took effect but its command still runs')
        self.set_outside('set-mute', first, 1)
        self.set_default(second)
        self.wait_for(lambda: self.state()['source'] == second, 'second input is the default')
        self.assertEqual(self.call('muteInput', 'true'), 'true')
        self.wait_for(lambda: self.muted(second), 'the mute stopped that command')
        # This one is sent after everything that was accepted before it.
        self.assertEqual(self.call('muteInput', 'false'), 'true')
        self.wait_for(lambda: not self.muted(second), 'a later unmute arrived')
        self.assertTrue(self.muted(first), 'the outside mute was undone')
        self.set_default(first)
        self.wait_for(lambda: (state := self.state())['source'] == first and state['inputMuted'], 'and it is shown')

    def test_a_mute_stopped_for_another_one_is_sent_again(self):
        first, second = self.devices[2], self.node('audio-test-second-source')
        self.linger('set-mute', first, 1)
        self.assertEqual(self.call('muteInput', 'true'), 'true')
        self.wait_for(lambda: self.muted(first), 'the first mute still runs')
        self.set_default(second)
        self.wait_for(lambda: self.state()['source'] == second, 'second input is the default')
        self.assertEqual(self.call('muteInput', 'true'), 'true')
        self.wait_for(lambda: self.muted(second), 'the second mute did not wait')
        self.wait_for(lambda: self.calls().count(f'set-mute {first} 1') == 2, 'the first one is confirmed')
        self.assertTrue(self.muted(first))

    def test_a_mute_that_is_always_stalled_lets_another_input_through(self):
        first, second = self.devices[2], self.node('audio-test-second-source')
        self.set_outside('set-mute', second, 1)
        self.hold('set-mute 1')
        self.assertEqual(self.call('muteInput', 'true'), 'true')
        self.wait_for(lambda: (self.root / 'write-held').exists(), 'first mute stalled')
        self.set_default(second)
        self.wait_for(lambda: self.state()['source'] == second and self.state()['inputMuted'], 'second input is the default')
        self.assertEqual(self.call('muteInput', 'false'), 'true')
        self.wait_for(lambda: not self.muted(second), 'the unmute of the second input arrived')
        self.wait_for(lambda: 'Gave up muting the input device' in (self.root / 'qs.log').read_text(), 'first mute given up')
        # This one is sent after everything that still waits.
        self.assertEqual(self.call('muteInput', 'false'), 'true')
        self.wait_for(lambda: self.calls().count(f'set-mute {second} 0') == 2, 'another unmute sent')
        sent = [line for line in self.calls().splitlines() if line.startswith('set-mute') and int(line.split()[1]) in (first, second)]
        mute, unmute = f'set-mute {first} 1', f'set-mute {second} 0'
        self.assertEqual(sent, [mute, unmute, mute, unmute])
        self.assertTrue(self.muted(first), 'the mute arrived through PipeWire')
        self.set_default(first)
        self.wait_for(lambda: (state := self.state())['source'] == first and state['inputMuted'], 'and it is shown')

    def test_a_held_volume_write_delays_neither_mute_nor_unmute(self):
        source = self.devices[2]
        self.hold('set-volume')
        self.assertEqual(self.call('setInput', source, 0.4), 'true')
        self.wait_for(lambda: (self.root / 'write-held').exists(), 'volume write held')
        self.assertEqual(self.call('muteInput', 'true'), 'true')
        self.wait_for(lambda: self.muted(source), 'the mute arrived while the volume write was held')
        self.assertEqual(self.call('muteInput', 'false'), 'true')
        self.wait_for(lambda: not self.muted(source), 'and so did the unmute')
        self.assertEqual(self.calls().count(f'set-volume {source} '), 1, 'the volume write was sent again')
        self.release()
        self.wait_for(lambda: self.level(source) == 0.4 and not self.state()['inputBusy'], 'volume arrived')

    def end_stalled(self):
        try:
            os.kill(int((self.root / 'stalled').read_text()), signal.SIGKILL)
        except ProcessLookupError:
            pass

    def test_a_stalled_command_is_stopped_and_the_newest_change_sent(self):
        sink = self.devices[0]
        (self.root / 'stall').touch()
        self.call('setOutput', sink, 0.4)
        self.wait_for(lambda: (self.root / 'stalled').exists()
                      and (self.root / 'stalled').read_text().strip(), 'write stalled')
        self.addCleanup(self.end_stalled)
        self.call('setOutput', sink, 0.55)
        self.call('setOutput', sink, 0.65)
        self.wait_for(lambda: self.level(sink) == 0.65 and not self.state()['outputBusy'], 'newest change after a stall')
        stalled = (self.root / 'stalled').read_text().strip()
        self.assertFalse(Path('/proc', stalled).exists(), 'the stalled wpctl is still running')

    def test_a_refused_change_is_reported(self):
        sink, second_sink, _source = self.devices
        self.assertEqual(self.call('setOutput', second_sink, 0.9), 'false')
        self.assertEqual(self.state()['volume'], 0.3)
        # wpctl refuses after the default device changed: the change still belongs
        # to the old device, and the new one neither gets nor shows it.
        other_level = self.level(second_sink)
        self.hold('set-volume')
        self.assertEqual(self.call('setDefaultOutput', 0.8), 'true')
        self.wait_for(lambda: (self.root / 'write-held').exists(), 'write held')
        self.set_default(second_sink)
        self.wait_for(lambda: self.state()['sink'] == second_sink, 'default changed during the write')
        (self.root / 'refuse').touch()
        (self.root / 'write-resume').touch()
        self.wait_for(lambda: self.level(sink) == 0.8 and not self.state()['outputBusy'],
                      'refused change went through PipeWire to its own device')
        self.wait_for(lambda: self.state()['volume'] == other_level, 'the new device shows its own volume')
        self.assertEqual(self.level(second_sink), other_level)
        self.assertRegex((self.root / 'qs.log').read_text(), 'wpctl did not change the default output')

    def play(self, name):
        """One silent stream; every one looks the same to PipeWire. WirePlumber must
        not give it the last one's volume."""
        path = self.root / 'silence.wav'
        if not path.exists():
            with wave.open(str(path), 'wb') as silence:
                silence.setnchannels(1)
                silence.setsampwidth(2)
                silence.setframerate(8000)
                silence.writeframes(bytes(2 * 8000 * 300))
        with (self.root / (name + '.log')).open('wb') as output:
            process = subprocess.Popen(
                ['pw-cat', '--playback', '--properties',
                 '{ application.name = "Same app" media.name = "Same track" media.role = "Music" state.restore-props = false }', str(path)],
                env=self.env, stdout=output, stderr=subprocess.STDOUT)
        self.addCleanup(self.stop, process)
        return process

    def streams(self):
        reply = self.call('streams')
        return json.loads(reply) if reply.startswith('[') else []

    def wait_for_streams(self, count):
        self.wait_for(lambda: len(self.streams()) == count, f'{count} streams listed')
        return [stream['id'] for stream in self.streams()]

    def test_equal_streams_of_one_app_are_told_apart(self):
        first = self.play('first')
        one, = self.wait_for_streams(1)
        self.play('second')
        two, = set(self.wait_for_streams(2)) - {one}
        self.call('setStream', one, 0.2)
        self.call('setStream', two, 0.8)
        self.call('muteStream', one, 'true')
        self.call('enforceStreams')
        self.wait_for(lambda: self.level(one) == 0.2 and self.level(two) == 0.8, 'both streams keep their own volume')
        self.assertEqual((self.muted(one), self.muted(two)), (True, False))
        first.terminate()
        self.wait_for_streams(1)
        self.play('third')
        three, = set(self.wait_for_streams(2)) - {two}
        self.call('enforceStreams')
        self.wait_for(lambda: self.level(three) == 1.0 and self.level(two) == 0.8, 'a new stream starts from its own volume')
        self.assertFalse(self.muted(three))


if __name__ == '__main__':
    unittest.main(verbosity=2)
