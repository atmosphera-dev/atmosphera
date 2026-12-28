"""See the image decoder at work from outside: its requests, its replies and its processes.

The shell decodes in ImvQml's helper processes. decoder-observer.c is preloaded
into a fixture's shell, and its helpers inherit it. Nothing of the shell or of
ImvQml is replaced.
"""
import json
import os
from pathlib import Path
import subprocess

SOURCE = Path(__file__).resolve().parent / 'fixtures/image-decoding/decoder-observer.c'


def image_key(path):
    """How the log names an image: its size and the FNV-1a hash of its first 64 KiB."""
    value = 14695981039346656037
    with Path(path).open('rb') as image:
        for byte in image.read(65536):
            value = (value ^ byte) * 1099511628211 % 2 ** 64
        return f'{os.fstat(image.fileno()).st_size}-{value:016x}'


def alive(pid):
    """Whether a process still runs. One that has ended but wasn't reaped yet doesn't count."""
    try:
        return Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[0] not in 'ZX'
    except (FileNotFoundError, ProcessLookupError):
        return False


def requests_in(log, path=None):
    """The log's rows, or those that belong to requests for this image."""
    log = Path(log)
    # A helper that was stopped while it wrote can leave half a line.
    rows = [json.loads(line) for line in log.read_text().splitlines() if line.endswith('}')] if log.exists() else []
    if path is None:
        return rows
    key = image_key(path)
    serials = {(row['pid'], row['serial']) for row in rows if row['image'] == key}
    return [row for row in rows if (row['pid'], row['serial']) in serials]


class DecoderObserver:
    def __init__(self, folder):
        self.folder = folder
        self.log = folder / 'decoder.jsonl'
        self.holding = folder / 'hold'
        self.holding.mkdir(parents=True)
        self.library = folder / 'decoder-observer.so'
        subprocess.run(['cc', '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-fPIC', '-shared', str(SOURCE), '-ldl',
                        '-o', str(self.library)], check=True, capture_output=True, text=True, timeout=120)

    def environment(self):
        return dict(LD_PRELOAD=str(self.library), IMAGE_DECODER_LOG=str(self.log), IMAGE_DECODER_HOLD=str(self.holding))

    def hold(self, path):
        """Let requests for this image wait in the helper until the returned file is removed."""
        file = self.holding / image_key(path)
        file.touch()
        return file

    def count(self, event, path):
        return sum(row['event'] == event for row in requests_in(self.log, path))
