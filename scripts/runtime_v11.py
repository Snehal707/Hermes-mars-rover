"""Acknowledge pause and stop before releasing the private Gazebo process."""
from contextlib import contextmanager
import os
import signal
import subprocess
import tempfile
import time


def shutdown(node, server):
    from gz.msgs10.server_control_pb2 import ServerControl
    from gz.msgs10.world_control_pb2 import WorldControl
    from gz.msgs10.boolean_pb2 import Boolean

    for service, request in (("/world/mars_surface/control", WorldControl(pause=True)),
                             ("/server_control", ServerControl(stop=True))):
        ok, response = node.request(service, request, type(request), Boolean, 3000)
        if not ok or not response.data:
            raise RuntimeError(f"Gazebo did not acknowledge {service}")
        # Allow physics, rendering and transport callbacks to drain after pausing.
        if isinstance(request, WorldControl):
            time.sleep(.5)
    if server.wait(timeout=10):
        raise RuntimeError("Gazebo exited abnormally")


@contextmanager
def process(*command, stdout):
    from gz.transport13 import Node

    if (os.environ.get("GZ_IP") != "127.0.0.1"
            or not os.environ.get("GZ_PARTITION", "").startswith(("verified_", "fixed_"))):
        raise RuntimeError("A private v11 partition is required")
    node = Node()
    with tempfile.TemporaryFile() as diagnostics:
        server = subprocess.Popen(command, stdout=stdout, stderr=diagnostics, start_new_session=True)
        try:
            yield server
            if server.poll() is not None:
                raise RuntimeError("Gazebo exited before shutdown")
            shutdown(node, server)
            # Some launchers return success even if a native child crashed.
            diagnostics.seek(0)
            if any(line.startswith((b"Segmentation fault", b"Aborted", b"Stack trace"))
                   for line in diagnostics):
                raise RuntimeError("Gazebo emitted a native failure during the run or teardown")
        finally:
            if server.poll() is None:
                os.killpg(server.pid, signal.SIGTERM)
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(server.pid, signal.SIGKILL)
                    server.wait()
