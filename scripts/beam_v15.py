"""Synthetic active range scan. Only this instrument sees the scene.

Sample a horizontal plane in a level lane. Geometry is drawn from ordinary
single-link box primitives, including those hidden by rendering masks.
No collision shapes, passive reflector list, tags or placement messages.
"""

import json
import math

from bridge.array_v15 import BEAMS, BIN_M, MAX_BIN, TOPIC
from bridge.geometry_v11 import HULLS


def scan(half_width, boxes):
    # Input contains horizontal cross sections in array coordinates.
    # Intersect the four edges of each oriented rectangle with each beam.
    ranges = [math.inf] * BEAMS
    for x, y, yaw, length, width in boxes:
        c, s = math.cos(yaw), math.sin(yaw)
        points = [
            (x + c * u - s * v, y + s * u + c * v)
            for u, v in (
                (-length / 2, -width / 2),
                (length / 2, -width / 2),
                (length / 2, width / 2),
                (-length / 2, width / 2),
            )
        ]
        for i in range(BEAMS):
            h = half_width * (2 * i / (BEAMS - 1) - 1)
            crossing = []
            for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1]):
                if min(y0, y1) <= h <= max(y0, y1):
                    if y0 == y1:
                        crossing.extend((x0, x1))
                    else:
                        crossing.append(x0 + (h - y0) * (x1 - x0) / (y1 - y0))
            if crossing and max(crossing) >= 0:
                ranges[i] = min(ranges[i], max(0, min(crossing)))
    # An absent return is invalid, never an assertion of free space.
    return [math.floor(r / BIN_M) if r < MAX_BIN * BIN_M else -1 for r in ranges]


class ArraySensor:
    def configure(self, entity, sdf, ecm, event_mgr):
        from gz.msgs10.int32_v_pb2 import Int32_V
        from gz.sim8 import Link, Model, World, world_entity
        from gz.transport13 import Node

        self.node = Node()
        self.publisher = self.node.advertise(TOPIC, Int32_V)
        self.world = World(world_entity(ecm))
        model = Model(entity)
        self.body = Link(model.canonical_link(ecm))
        profile = "vacuum" if len(model.joints(ecm)) == 2 else "rover"
        self.front, self.width, _ = HULLS[profile]
        self.height = 0.055 if profile == "vacuum" else 0.65
        self.shapes = json.loads(sdf.get_string("boxes"))
        self.next = 0.0

    def pre_update(self, info, ecm):
        from gz.msgs10.int32_v_pb2 import Int32_V
        from gz.sim8 import Link, Model

        sim = info.sim_time.total_seconds()
        if sim < self.next:
            return
        self.next = sim + 0.02
        body = self.body.world_pose(ecm)
        yaw = body.rot().yaw()
        boxes = []
        for name, length, width, height in self.shapes:
            mid = self.world.model_by_name(ecm, name)
            if not mid:
                return
            pose = Link(Model(mid).canonical_link(ecm)).world_pose(ecm)
            p = pose.pos()
            if abs(p.z() - self.height) > height / 2:
                continue
            delta = p - body.pos()
            x = delta.x() * math.cos(yaw) + delta.y() * math.sin(yaw)
            y = delta.y() * math.cos(yaw) - delta.x() * math.sin(yaw)
            boxes.append((x - self.front, y, pose.rot().yaw() - yaw, length, width))
        msg = Int32_V(data=scan(self.width, boxes))
        msg.header.stamp.sec, msg.header.stamp.nsec = divmod(round(sim * 1e9), 10**9)
        self.publisher.publish(msg)


def get_system():
    return ArraySensor()
