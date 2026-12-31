"""Guest-only real folder-read gate shared by the chooser regressions.

Needs c++, pkg-config, fuse3 headers, fusermount3 and usable /dev/fuse. The
mount and backing files live in the case's disk-backed workspace. Mutations
are opt-in; unlink, rename and rmdir are available, but only unlink can be held.
No application code or libc calls are replaced. FUSE reports the blocked
caller's thread ID; waiting for its exit proves the released read has ended.
"""
import os
from pathlib import Path
import subprocess
import time


class FolderReadGate:
    def __init__(self, base, mount=None, mutations=False):
        self.base = base
        self.backing, self.mount = base / 'backing', mount or base / 'mount'
        self.backing.mkdir(parents=True)
        self.mount.mkdir(exist_ok=True)
        self.log = base / 'gate.log'
        self.readers = {}
        self.offsets = {}
        self.process = None
        self.mutations = mutations
        self.mutation_offsets = {}

    def wait(self, read, label):
        # The gate outlives the shell during cleanup, so its waits must not
        # depend on a shell fixture that has already stopped.
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            value = read()
            if value:
                return value
            time.sleep(0.05)
        raise AssertionError(f'folder gate never observed {label}: {self.lines()}')

    def start(self):
        source = Path(__file__).parent / 'fixtures/filechooser-read-gate.cpp'
        flags = subprocess.check_output(['pkg-config', '--cflags', '--libs', 'fuse3'], text=True, timeout=20).split()
        binary = self.base / 'read-gate'
        build = subprocess.run(['c++', '-std=c++20', '-O2', '-Wall', '-Wextra', '-Werror',
                                str(source), '-pthread', *flags, '-o', str(binary)],
                               capture_output=True, text=True, timeout=60)
        (self.base / 'build.log').write_text(build.stdout + build.stderr)
        build.check_returncode()
        with self.log.open('w') as log:
            self.process = subprocess.Popen([str(binary), str(self.backing), str(self.mount)] + (['mutations'] if self.mutations else []),
                                            stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT, text=True)
        self.wait(lambda: 'ready' in self.lines(), 'folder gate mount ready')

    def lines(self):
        if self.process and self.process.poll() is not None:
            raise AssertionError(f'folder gate exited: {self.log.read_text()}')
        return self.log.read_text().splitlines() if self.log.exists() else []

    def command(self, command):
        before = len(self.lines())
        self.process.stdin.write(command + '\n')
        self.process.stdin.flush()
        self.wait(lambda: 'ok ' + command in self.lines()[before:], command)

    def hold(self, path):
        relative = '/' + str(Path(path).relative_to(self.mount))
        self.readers[relative] = set()
        self.offsets[relative] = len(self.lines())
        self.command('hold ' + relative)
        return relative

    def held(self, relative):
        before = self.readers[relative]
        def find():
            found = {int(line.split(' ', 2)[1]) for line in self.lines()[self.offsets[relative]:]
                     if line.startswith('held ') and line.split(' ', 2)[2] == relative}
            return found - before
        found = self.wait(find, f'blocked folder read of {relative}')
        before.update(found)
        return found

    def release(self, relative):
        self.command('release ' + relative)
        self.wait(lambda: not any(Path(f'/proc/{tid}').exists() for tid in self.readers[relative]),
                  f'released folder readers of {relative} ended')

    def close(self):
        if not self.process:
            return
        try:
            if self.process.poll() is None:
                self.command('release-all')
        finally:
            # Also unmount after server failure. The chooser is stopped first
            # by the owner, so no directory descriptor is left in use.
            if os.path.ismount(self.mount):
                subprocess.run(['fusermount3', '-u', str(self.mount)], check=True, timeout=20)
            # End the command reader before waiting for C++ stream teardown.
            # Otherwise exit waits on std::cin while its thread waits for EOF.
            self.process.stdin.close()
            self.process.wait(timeout=20)
        assert not os.path.ismount(self.mount), f'gate mount leaked: {self.mount}'
        self.process = None

    def hold_mutation(self, kind, path):
        assert self.mutations and kind == 'unlink'
        key = kind + ' /' + str(Path(path).relative_to(self.mount))
        self.mutation_offsets[key] = len(self.lines())
        self.command('hold ' + key)
        return key

    def mutation_held(self, key):
        return self.wait(lambda: any(line.startswith('held-mutation ') and line.split(' ', 2)[2] == key
                                     for line in self.lines()[self.mutation_offsets[key]:]), f'held {key}')

    def release_mutation(self, key):
        self.command('release ' + key)
        self.wait(lambda: 'finished-mutation ' + key + ' 0' in self.lines()[self.mutation_offsets[key]:],
                  f'finished {key}')
