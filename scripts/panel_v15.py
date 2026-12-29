"""Synthetic two-contact gate actuator in a separate process.

Inputs are a fault recipe and an operator switch. No world, vehicle,
placement, or sensor subscriptions. The contacts represent two channels
on one gate, not two statistically independent instruments.
"""

import multiprocessing
import time

from bridge.access_v15 import CHANNEL


def transmit(pipe, mode):
    from gz.msgs10.int32_pb2 import Int32
    from gz.transport13 import Node

    node = Node()
    pub = node.advertise(CHANNEL, Int32)
    opened = False
    deadline = time.monotonic() + 100
    while time.monotonic() < deadline:
        if pipe.poll(0.02):
            try:
                opened = pipe.recv()
            except EOFError:
                return
            if opened is None:
                return
        if opened and mode == "offline":
            continue
        contacts = {"normal": 0, "stuck": 1, "common": 3}[mode] if opened else 3
        msg = Int32(data=contacts)
        msg.header.stamp.sec, msg.header.stamp.nsec = divmod(time.monotonic_ns(), 10**9)
        if not pub.publish(msg):
            return


class Panel:
    def __init__(self, mode, events):
        ctx = multiprocessing.get_context("spawn")
        self.events = events
        self.pipe, child = ctx.Pipe()
        self.process = ctx.Process(target=transmit, args=(child, mode), daemon=True)
        self.process.start()
        child.close()

    def set_open(self, value):
        self.events.append({"opened": value, "sent": time.monotonic()})
        self.pipe.send(value)

    def close(self):
        self.pipe.close()
        self.process.join(2)
        if self.process.is_alive():
            self.process.terminate()
            self.process.join(2)
