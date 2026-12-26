"""A Wayland display that hides chosen globals of another one, for tests.

Clients that connect to it see a compositor without those protocols. Everything
else, file descriptors included, passes through unchanged.
"""
import array
import contextlib
import socket
import struct
import threading

DISPLAY = 1
GET_REGISTRY = 1  # wl_display request
GLOBAL = 0  # wl_registry event


def messages(data):
    """The complete messages at the start of data, and what is left of it."""
    found = []
    while len(data) >= 8:
        _, header = struct.unpack_from('=II', data)
        size = header >> 16
        if size < 8 or len(data) < size:
            break
        found.append(data[:size])
        data = data[size:]
    return found, data


def announced(message):
    """The interface a wl_registry.global event names."""
    length = struct.unpack_from('=I', message, 12)[0]
    return message[16:16 + length - 1]


class HidingDisplay:
    def __init__(self, path, upstream, hidden):
        self.upstream = str(upstream)
        self.hidden = {name.encode() for name in hidden}
        self.listener = socket.socket(socket.AF_UNIX)
        self.listener.bind(str(path))
        self.listener.listen(16)
        threading.Thread(target=self.accept, daemon=True).start()

    def accept(self):
        while True:
            try:
                client = self.listener.accept()[0]
            except OSError:
                return
            server = socket.socket(socket.AF_UNIX)
            server.connect(self.upstream)
            registries = set()

            def from_client(message, registries=registries):
                target, header = struct.unpack_from('=II', message)
                if target == DISPLAY and header & 0xffff == GET_REGISTRY:
                    registries.add(struct.unpack_from('=I', message, 8)[0])
                return True

            def from_server(message, registries=registries):
                target, header = struct.unpack_from('=II', message)
                return not (target in registries and header & 0xffff == GLOBAL and announced(message) in self.hidden)

            threading.Thread(target=forward, args=(client, server, from_client), daemon=True).start()
            threading.Thread(target=forward, args=(server, client, from_server), daemon=True).start()

    def close(self):
        self.listener.close()


def forward(source, target, passes):
    """Copy messages that pass until either side is gone, then end both."""
    data, descriptors = b'', array.array('i')
    try:
        with contextlib.suppress(OSError):
            while True:
                chunk, ancillary, _, _ = source.recvmsg(65536, socket.CMSG_SPACE(253 * descriptors.itemsize))
                for level, kind, payload in ancillary:
                    if level == socket.SOL_SOCKET and kind == socket.SCM_RIGHTS:
                        descriptors.frombytes(payload[:len(payload) - len(payload) % descriptors.itemsize])
                if not chunk:
                    break
                found, data = messages(data + chunk)
                kept = b''.join([message for message in found if passes(message)])
                if not kept:
                    continue
                # Descriptors must arrive no later than the message that uses them.
                rights = [(socket.SOL_SOCKET, socket.SCM_RIGHTS, descriptors)] if descriptors else []
                sent = target.sendmsg([kept], rights)
                close_all(descriptors)
                target.sendall(kept[sent:])
    finally:
        close_all(descriptors)  # received, but never passed on
        for end in (source, target):
            with contextlib.suppress(OSError):
                end.shutdown(socket.SHUT_RDWR)
        source.close()  # The other direction closes the other one.


def close_all(descriptors):
    while descriptors:
        socket.close(descriptors.pop())
