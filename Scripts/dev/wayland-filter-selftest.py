#!/usr/bin/env python3
"""The filtering display passes descriptors on and keeps none of them."""
import os
import socket
import struct
import unittest

from wayland_filter import forward

MESSAGE = struct.pack('=II', 3, 8 << 16)


class Descriptors(unittest.TestCase):
    def setUp(self):
        self.client, self.source = socket.socketpair()
        self.target, self.server = socket.socketpair()
        for end in (self.client, self.source, self.target, self.server):
            self.addCleanup(end.close)
        reader, self.writer = os.pipe()
        self.addCleanup(os.close, reader)
        self.reader = reader

    def forward(self, data, passes=lambda message: True):
        """Send data with the pipe's writing end, forward it all."""
        socket.send_fds(self.client, [data], [self.writer])
        os.close(self.writer)
        self.client.shutdown(socket.SHUT_WR)
        forward(self.source, self.target, passes)

    def assertAllClosed(self):
        os.set_blocking(self.reader, False)
        # The end of a pipe is only read once nobody can write to it.
        self.assertEqual(os.read(self.reader, 1), b'')

    def test_a_forwarded_descriptor_belongs_to_the_receiver(self):
        self.forward(MESSAGE)
        data, received, _, _ = socket.recv_fds(self.server, 100, 4)
        self.assertEqual((data, len(received)), (MESSAGE, 1))
        with self.assertRaises(BlockingIOError):
            self.assertAllClosed()
        os.close(received[0])
        self.assertAllClosed()

    def test_a_receiver_that_is_gone(self):
        self.server.close()
        self.forward(MESSAGE)
        self.assertAllClosed()

    def test_an_incomplete_message(self):
        self.forward(MESSAGE[:4])
        self.assertAllClosed()

    def test_a_hidden_message(self):
        self.forward(MESSAGE, lambda message: False)
        self.assertAllClosed()

    def test_a_filter_that_fails(self):
        with self.assertRaises(struct.error):
            self.forward(MESSAGE, lambda message: struct.unpack('=II', b''))
        self.assertAllClosed()


if __name__ == '__main__':
    unittest.main(verbosity=2)
