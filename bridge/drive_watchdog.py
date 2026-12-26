"""Experimental Gazebo server system for an isolated v7 simulation only."""
import threading
import time
import xml.etree.ElementTree as ET

from bridge.guard_v7 import ACTUATOR, LEASE, MAX_SPEED

OUTPUT = "/v7/leased_drive"


def install(folder):
    """Route only the generated rover's DiffDrive through the system."""
    path = folder / "perseverance/model.sdf"
    tree = ET.parse(path)
    model = tree.find("model")
    topic = model.find("plugin[@name='gz::sim::systems::DiffDrive']/topic")
    if topic.text != ACTUATOR:
        raise ValueError("Unexpected drive profile")
    topic.text = OUTPUT
    plugin = ET.SubElement(model, "plugin", filename="gz-sim-python-system-loader-system",
                           name="gz::sim::systems::PythonSystemLoader")
    ET.SubElement(plugin, "module_name").text = "bridge.drive_watchdog"
    tree.write(path)


class Lease:
    """Expiry is permanent for this world, including on a late renewal."""
    def __init__(self):
        self.ready = False
        self.tripped = False
        self.deadline = None

    def check(self, now):
        if self.deadline is not None and now >= self.deadline:
            self.tripped = True
        return self.tripped

    def accept(self, now, msg):
        x, a = msg.linear, msg.angular
        if self.check(now) or not (0 <= x.x <= MAX_SPEED and x.y == x.z == a.x == a.y == a.z == 0):
            self.tripped = True
        elif x.x == 0:
            self.ready = True
            self.deadline = None
        elif not self.ready:
            self.tripped = True
        else:
            self.deadline = now + LEASE
            return x.x
        return 0.


class DriveWatchdog:
    def configure(self, entity, sdf, ecm, event_mgr):
        from gz.transport13 import Node
        from gz.msgs10.twist_pb2 import Twist
        self.message = Twist
        self.lock = threading.Lock()
        self.lease = Lease()
        self.next_zero = 0.
        self.node = Node()
        self.output = self.node.advertise(OUTPUT, Twist)
        if not self.node.subscribe(Twist, ACTUATOR, self.receive):
            raise RuntimeError("Cannot subscribe to monitored drive")

    def send(self, speed):
        msg = self.message()
        msg.linear.x = speed
        msg.angular.z = 0.
        if not self.output.publish(msg):
            self.lease.tripped = True

    def receive(self, msg):
        with self.lock:
            self.send(self.lease.accept(time.monotonic(), msg))

    def pre_update(self, info, ecm):
        with self.lock:
            now = time.monotonic()
            if self.lease.check(now) and now >= self.next_zero:
                self.send(0.)
                self.next_zero = now + .05

    def reset(self, info, ecm):
        with self.lock:
            self.lease.tripped = True
            self.send(0.)

    def shutdown(self):
        self.node.unsubscribe(ACTUATOR)


def get_system():
    return DriveWatchdog()
