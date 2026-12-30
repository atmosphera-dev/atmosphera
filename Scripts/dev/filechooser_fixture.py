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
