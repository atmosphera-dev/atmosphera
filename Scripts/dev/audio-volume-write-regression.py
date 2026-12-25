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
            # A write held by a test must not reach the limit on a busy machine.
            device = shell / 'Services/Media/WpctlDevice.qml'
            text = device.read_text()
            self.assertEqual(text.count('limit: 5000'), 2, 'WpctlDevice limits changed; review this fixture')
            device.write_text(text.replace('limit: 5000', f'limit: {PATIENCE * 1000}'))
        for name in ('home', 'run', 'cache', 'state', 'data', 'config/atmosphera', 'bin'):
            (root / name).mkdir(parents=True, mode=0o700)
        settings = json.loads((SOURCE / 'Configs/defaults.json').read_text())
        settings['audio']['volumeFeedback'] = False
        (root / 'config/atmosphera/settings.json').write_text(json.dumps(settings))
        display = Path(os.environ.get('WAYLAND_DISPLAY', 'wayland-0'))
        if not display.is_absolute():
            display = Path(os.environ['XDG_RUNTIME_DIR']) / display
        address = f'unix:path={root}/run/bus'
        self.env = dict(os.environ, HOME=str(root / 'home'), XDG_RUNTIME_DIR=str(root / 'run'),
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
            'if [ "$1" = set-mute ] && [ -f "$AUDIO_TEST_STATE/stall" ]; then\n'
            '  rm "$AUDIO_TEST_STATE/stall"\n'
            '  echo $$ > "$AUDIO_TEST_STATE/stalled"\n'
            '  exec sleep 600\n'
            'fi\n'
            'if [ "$1" = get-volume ] && [ -f "$AUDIO_TEST_STATE/hold" ]; then\n'
            '  rm "$AUDIO_TEST_STATE/hold"\n'
            '  value=$(/usr/bin/wpctl "$@") || exit $?\n'
            '  touch "$AUDIO_TEST_STATE/captured"\n'
            '  while [ ! -e "$AUDIO_TEST_STATE/resume" ]; do sleep 0.03; done\n'
            '  printf "%s\\n" "$value"\n'
            'else\n'
            '  if [ "$1" = set-mute ] && [ -f "$AUDIO_TEST_STATE/hold-write" ]; then\n'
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
        (root / 'hold-write').touch()
        self.call('setOutput', sink, 0.48)
        self.wait_for(lambda: (root / 'write-held').exists(), 'write held before the backend resolves the target')
        self.set_default(second_sink)
        self.wait_for(lambda: self.state()['sink'] == second_sink, 'default changed during an admitted write')
        (root / 'write-resume').touch()
        self.wait_for(lambda: self.level(sink) == 0.48 and not self.state()['outputBusy'], 'admitted write stayed on its original node')
        self.assertEqual(self.level(second_sink), other_level)

    def test_changes_made_during_a_write_are_delivered(self):
        sink = self.devices[0]
        (self.root / 'hold-write').touch()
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

    def switch_with_a_change_waiting(self, setter, mute, kind, shown, muted, first, second):
        """Mute `first` behind a slow write, make `second` the default and change that too."""
        self.set_default(first)
        self.wait_for(lambda: self.state()[kind] == first, f'first {kind} is the default')
        untouched = self.level(second)
        (self.root / 'hold-write').touch()
        self.assertEqual(self.call(setter, first, 0.4), 'true')
        self.wait_for(lambda: (self.root / 'write-held').exists(), 'slow write held')
        self.assertEqual(self.call(mute, 'true'), 'true')
        self.assertIs(self.state()[muted], True)
        self.set_default(second)
        self.wait_for(lambda: (state := self.state())[kind] == second and state[shown] == untouched
                      and state[muted] is False, f'the new {kind} shows its own state')
        self.set_default(first)
        self.wait_for(lambda: (state := self.state())[kind] == first and state[shown] == 0.4
                      and state[muted] is True, f'the first {kind} shows its accepted change again')
        self.set_default(second)
        self.wait_for(lambda: self.state()[kind] == second, f'second {kind} is the default')
        self.assertEqual(self.call(setter, second, 0.6), 'true')
        self.assertFalse(self.muted(first), 'the mute was not waiting')
        (self.root / 'write-resume').touch()
        self.wait_for(lambda: self.muted(first) and self.level(first) == 0.4, f'the mute reached the first {kind}')
        self.wait_for(lambda: self.level(second) == 0.6 and self.state()[shown] == 0.6,
                      f'the second {kind} got its own change')
        self.assertFalse(self.muted(second))
        self.assertIs(self.state()[muted], False)
        self.assertNotIn(f'set-mute {second} 1', (self.root / 'calls').read_text())
        self.assertNotRegex((self.root / 'calls').read_text(), 'set-(mute|volume) @DEFAULT')

    def test_a_waiting_mute_reaches_the_input_it_was_made_for(self):
        self.switch_with_a_change_waiting('setInput', 'muteInput', 'source', 'inputVolume', 'inputMuted',
                                          self.devices[2], self.node('audio-test-second-source'))

    def test_a_waiting_mute_reaches_the_output_it_was_made_for(self):
        self.switch_with_a_change_waiting('setOutput', 'muteOutput', 'sink', 'volume', 'muted', *self.devices[:2])

    def test_a_change_for_a_removed_device_goes_nowhere_else(self):
        sink, second_sink, _source = self.devices
        (self.root / 'hold-write').touch()
        self.call('setOutput', sink, 0.4)
        self.wait_for(lambda: (self.root / 'write-held').exists(), 'slow write held')
        self.assertEqual(self.call('muteOutput', 'true'), 'true')
        subprocess.run(['pw-cli', 'destroy', str(sink)], env=self.env, capture_output=True, check=True, timeout=PATIENCE)
        self.set_default(second_sink)
        self.wait_for(lambda: self.state()['sink'] == second_sink, 'the other output took over')
        self.assertEqual(self.call('setOutput', second_sink, 0.6), 'true')
        (self.root / 'write-resume').touch()
        self.wait_for(lambda: self.level(second_sink) == 0.6 and not self.state()['outputBusy'], 'later change delivered')
        self.assertFalse(self.muted(second_sink))
        self.assertNotRegex((self.root / 'calls').read_text(), r'set-mute \S+ 1')
        self.assertIn('device went away before its change was made', (self.root / 'qs.log').read_text())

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
        (self.root / 'hold-write').touch()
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
