#!/usr/bin/env python3
"""Watch niri drop-in directories while the shell keeps stdin open."""
import math
import os
from pathlib import Path
import select
import sys
import time

from snippets import snippet_directories, snippet_paths

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from path_watch import directory_edges, relevant_event, replace_watches, send


DEBOUNCE_SECONDS = 0.05


def watch_targets():
    directories = [path for path, _ in snippet_directories()]
    return dict(files=dict.fromkeys(str(file) for path in directories for file in snippet_paths(path)),
                dirs={str(path): {'glob': True} for path in directories})


def install_snippet_watches(poll, fd):
    """Watch the current snippets, including any that appeared during installation."""
    targets = watch_targets()
    edges = directory_edges(targets)
    while True:
        fd, dirs = replace_watches(poll, fd, targets)
        targets = watch_targets()
        installed, edges = edges, directory_edges(targets)
        if edges == installed:
            return fd, dirs


def watch():
    poll = select.poll()
    poll.register(0, select.POLLIN | select.POLLHUP)
    fd, dirs = install_snippet_watches(poll, None)
    deadline = None
    try:
        send('ready')
        while True:
            timeout = None if deadline is None else max(0, math.ceil((deadline - time.monotonic()) * 1000))
            ready = dict(poll.poll(timeout))
            if 0 in ready and not os.read(0, 65536):
                return
            if fd in ready and relevant_event(os.read(fd, 65536), dirs):
                deadline = time.monotonic() + DEBOUNCE_SECONDS
            if deadline is not None and time.monotonic() >= deadline:
                fd, dirs = install_snippet_watches(poll, fd)
                deadline = None
                send('changed')
    finally:
        os.close(fd)


if __name__ == '__main__':
    try:
        watch()
    except (OSError, ValueError, RuntimeError) as error:
        sys.exit(f'watch-snippets: {error}')
