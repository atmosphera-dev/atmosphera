"""Small filesystem boundaries shared by the chooser's test fixtures."""
import os
import socket


def listing_socket(folder):
    previous = os.getcwd()
    try:
        os.chdir(folder)
        with socket.socket(socket.AF_UNIX) as endpoint:
            endpoint.bind("socket")
    finally:
        os.chdir(previous)


def shell_settings(entry, probe):
    """The probe with the Env pragmas of the shell's own entry file, so Qt runs in tests as it does there."""
    lines = [line for line in entry.splitlines() if line.startswith("//@ pragma Env ")]
    return "".join(line + "\n" for line in lines) + probe
