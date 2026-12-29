"""Transport to a tool-free, isolated Hermes process. AI can only propose a request."""

import atexit
import json
import os
import select
import subprocess
import tempfile
from pathlib import Path

from v16.bench import require
from v16.collect import digest


class Planner:
    def __init__(self):
        env = Path(os.environ["HERMES_LAB_PYTHON"]).absolute()
        root = Path(os.environ["HERMES_LAB_AGENT"]).resolve()
        self.home = tempfile.TemporaryDirectory()
        home = self.home.name
        self.worker = Path(__file__).with_name("worker.py")
        self.p = subprocess.Popen(
            [str(env), "-I", "-B", str(self.worker), str(root)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            cwd=home,
            env={
                "HOME": home,
                "HERMES_HOME": home,
                "HERMES_OFFLINE": "1",
                "PATH": "/usr/bin:/bin",
            },
        )
        atexit.register(self.close)

    def close(self):
        self.p.stdin.close()
        try:
            self.p.wait(5)
        except subprocess.TimeoutExpired:
            self.p.terminate()
            self.p.wait()
        self.home.cleanup()

    def __call__(self, message):
        self.p.stdin.write(json.dumps([message]) + "\n")
        self.p.stdin.flush()
        require(select.select([self.p.stdout], [], [], 60)[0], "model timeout")
        answer = json.loads(self.p.stdout.readline())
        answer["driver"] = digest(
            self.worker.read_bytes() + Path(__file__).read_bytes()
        )
        return answer
