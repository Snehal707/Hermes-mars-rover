"""Loopback diagnostic. The simulated instrument alone receives the fault setting."""

import threading
from scripts.points_v15 import Points, project

INPUT = "/v15/lab/receiver_fault"
OBSERVE = "/v15/lab/reference_trace"
FAILED = -2


def measure(points, width, mode):
    if mode not in (0, 1, 2):
        raise ValueError("unknown injection")
    if mode == 2:
        points = [p for p in points if not p[0] < 1.5]
    signal = project(points, width, mode == 1)
    ref = project([(0.75, 0, 0.1)], width, mode == 1)
    return signal, ref, signal if ref == 75 else FAILED


class Reference(Points):
    def configure(self, entity, sdf, ecm, event_mgr):
        from gz.msgs10.int32_pb2 import Int32
        from gz.msgs10.int32_v_pb2 import Int32_V

        super().configure(entity, sdf, ecm, event_mgr)
        self.mode = 0
        self.lock = threading.Lock()
        self.diagnostics = self.node.advertise(OBSERVE, Int32_V)
        if not self.node.subscribe(Int32, INPUT, self.inject):
            raise RuntimeError("receiver fault subscription")

    def inject(self, msg):
        with self.lock:
            self.mode = msg.data

    def reading(self, points, stamp):
        from gz.msgs10.int32_v_pb2 import Int32_V

        with self.lock:
            mode = self.mode
        signal, ref, value = measure(points, self.width, mode)
        log = Int32_V(data=[mode, signal, ref, value])
        log.header.stamp.sec, log.header.stamp.nsec = divmod(stamp, 10**9)
        self.diagnostics.publish(log)
        return value

    def shutdown(self):
        self.node.unsubscribe(INPUT)


def get_system():
    return Reference()
