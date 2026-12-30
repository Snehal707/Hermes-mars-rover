"""The model only sees synthetic text. Each child has its own empty home."""

import json
import os
import select
import socket
import subprocess
import tempfile
from pathlib import Path

from v16.bench import require


class Planner:
    def __init__(self):
        self.p = None

    def start(self):
        self.home = tempfile.TemporaryDirectory()
        home = self.home.name
        self.channel, remote = socket.socketpair()
        self.channel.settimeout(180)
        with remote:
            self.p = subprocess.Popen(
                [
                    os.environ["HERMES_LAB_PYTHON"],
                    "-I",
                    "-B",
                    str(Path(__file__).with_name("worker.py")),
                    os.environ["HERMES_LAB_AGENT"],
                ],
                stdin=remote,
                stdout=remote,
                cwd=home,
                env={
                    "HOME": home,
                    "HERMES_HOME": home,
                    "HERMES_OFFLINE": "1",
                    "PATH": "/usr/bin:/bin",
                },
            )
        self.reader = self.channel.makefile("rb")

    def close(self):
        if self.p is None:
            return
        self.reader.close()
        self.channel.close()
        try:
            self.p.wait(10)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()
        self.p = None
        self.home.cleanup()

    def disconnect(self):
        self.p.kill()
        code = self.p.wait(10)
        self.close()
        return code

    def drop_link(self):
        self.channel.shutdown(socket.SHUT_RDWR)
        require(self.reader.read(1) == b"", "link still open")
        code = self.p.wait(10)
        self.close()
        return code

    def __call__(self, message):
        if self.p is None:
            self.start()
        self.channel.sendall((json.dumps([message]) + "\n").encode())
        require(select.select([self.channel], [], [], 180)[0], "model timeout")
        return json.loads(self.reader.readline(4096))
