#!/usr/bin/env python3
"""Pass Chromium's length-prefixed native messages through a private user socket."""
import os
from pathlib import Path
import select
import socket
import sys

HOME = Path.home() / "Library/Application Support/esp-ai-usage/music"
SOCKET = HOME / "dial.sock"


def relay(path):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.connect(str(path))
        while True:
            for source in select.select([0, sock], [], [])[0]:
                if source == 0:
                    data = os.read(0, 65536)
                    if not data:
                        return
                    sock.sendall(data)
                else:
                    data = sock.recv(65536)
                    if not data:
                        return
                    sys.stdout.buffer.write(data)
                    sys.stdout.buffer.flush()


if __name__ == "__main__":
    try:
        relay(SOCKET)
    except OSError:
        sys.exit(1)
