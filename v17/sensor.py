"""Independent of point/footprint fault injection, still shares the Gazebo world."""

import math
import struct
import threading
import xml.etree.ElementTree as ET

from v16.bench import require
from v16.fixture import BODIES, world


def scene(profile, nonce, hidden=False):
    root = ET.fromstring(world(profile, nonce))
    lane = root.find("world")
    lane.append(
        ET.fromstring(
            '<plugin filename="gz-sim-sensors-system" name="gz::sim::systems::Sensors"><render_engine>ogre2</render_engine></plugin>'
        )
    )
    base = lane.find(f"model[@name='{profile}']/link[@name='base_link']")
    front = BODIES[profile][0]
    base.append(
        ET.fromstring(
            f'<sensor name="curtain" type="depth_camera"><pose>{front + 0.005} 0 .09 0 0 0</pose><topic>/optical/{nonce}</topic><always_on>1</always_on><update_rate>50</update_rate><camera><horizontal_fov>2.4</horizontal_fov><image><width>128</width><height>12</height></image><clip><near>0.025</near><far>14</far></clip></camera></sensor>'
        )
    )
    lane.append(
        ET.fromstring(
            f'<model name="backstop"><static>true</static><pose>{front + 3.61} 0 .5 0 0 0</pose><link name="backdrop"><visual name="panel"><geometry><box><size>.02 24 2</size></box></geometry></visual></link></model>'
        )
    )
    if hidden:
        link = lane.find("model[@name='obstacle']/link")
        link.remove(link.find("visual"))
    return ET.tostring(root)


def summarize(m):
    if (m.width, m.height, m.step, len(m.data), m.pixel_format_type) != (
        128,
        12,
        512,
        6144,
        13,
    ):
        return []
    return [
        int(x * 1000) if math.isfinite(x) and 0 < x < 5 else -1
        for x in struct.unpack_from("<128f", m.data, 5 * 512)
    ]


class Reader:
    def __init__(self, nonce):
        from gz.msgs10.image_pb2 import Image
        from gz.transport13 import Node

        self.node = Node()
        self.topic = "/optical/" + nonce
        self.lock = threading.Condition()
        self.frame = None

        def receive(m):
            with self.lock:
                stamp = m.header.stamp
                self.frame = [stamp.sec * 1000000000 + stamp.nsec, summarize(m)]
                self.lock.notify()

        self.receive = receive
        require(self.node.subscribe(Image, self.topic, receive), "optical subscription")

    def read(self, n):
        with self.lock:
            if n % 4 == 0:
                self.lock.wait_for(
                    lambda: self.frame and self.frame[0] >= (n - 3) * 5000000,
                    timeout=0.03,
                )
            return self.frame

    def close(self):
        self.node.unsubscribe(self.topic)
