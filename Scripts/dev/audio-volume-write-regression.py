#!/usr/bin/env python3
"""Exercise AudioService writes against a private PipeWire sink and source."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest


SOURCE = Path(__file__).resolve().parents[2]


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
        deadline = time.monotonic() + 12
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
                                env=self.env, capture_output=True, text=True, timeout=4)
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

    def test_node_target_readback_and_failed_launch(self):
        self.root = root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shell = root / 'shell'
        shutil.copytree(SOURCE, shell, symlinks=True,
                        ignore=shutil.ignore_patterns('.git', '.envrc', '.qmlls.ini', '__pycache__'))
        self.probe = shell / 'audio-volume-write.qml'
        self.probe.write_text((SOURCE / 'Scripts/dev/fixtures/audio-volume-write.qml').read_text())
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
        self.set_default(sink)
        self.set_default(source)
        self.wait_for(lambda: (state := self.state()).get('source') == source and state['sink'] == sink,
                      'selected fixtures are the default devices')

        self.call('setOutput', sink, 0.3)
        self.wait_for(lambda: self.level(sink) == 0.3 and not self.state()['outputBusy'], 'initial output write')
        (root / 'hold').touch()
        self.call('refreshOutput')
        self.wait_for(lambda: (root / 'captured').exists(), 'prior volume read captured')
        position = len(self.state()['changes'])
        self.call('setOutput', sink, 0.64)
        self.wait_for(lambda: self.level(sink) == 0.64 and not self.state()['outputBusy'], 'targeted output write')
        read_count = (root / 'calls').read_text().count('get-volume @DEFAULT_AUDIO_SINK@')
        (root / 'resume').touch()
        self.wait_for(lambda: (root / 'calls').read_text().count('get-volume @DEFAULT_AUDIO_SINK@') > read_count,
                      'fresh output read after discarding old capture')
        self.assertNotIn(0.3, self.state()['changes'][position:])
        self.call('setInput', source, 0.71)
        self.wait_for(lambda: self.level(source) == 0.71 and not self.state()['inputBusy'], 'targeted input write')
        self.assertIn(f'set-volume {sink} 64%', (root / 'calls').read_text())
        self.assertIn(f'set-volume {source} 71%', (root / 'calls').read_text())

        invalid_shell = root / 'bin/sh'
        invalid_shell.write_text('#!/missing-audio-test-interpreter\n')
        invalid_shell.chmod(0o700)
        self.call('setOutput', sink, 0.75)
        self.wait_for(lambda: not self.state()['outputBusy'], 'failed output launch cleared busy')
        self.call('setInput', source, 0.63)
        self.wait_for(lambda: not self.state()['inputBusy'], 'failed input launch cleared busy')
        self.wait_for(lambda: (root / 'qs.log').read_text().count('Process failed to start') == 2,
                      'both commands hit the real failed-start path')
        invalid_shell.unlink()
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


if __name__ == '__main__':
    unittest.main(verbosity=2)
