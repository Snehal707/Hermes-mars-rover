"""Synthetic horizontal ray array. Independent passive surface map, ideal link poses.

Only for straight approaches in the controlled level test lane. No sensor tags,
collision or visual queries, driver placement commands or motion decisions.
"""

import json
import math
from bridge.echo_v15 import TOPIC
from bridge.geometry_v11 import HULLS


def trace(width, boxes):
    # Parallel rays spaced at most 50 mm. Each box is a planar local rectangle
    # expressed in the array frame as center, yaw, length and breadth.
    count = 2 * math.ceil(width / 0.05)
    best = math.inf
    for x, y, yaw, length, breadth in boxes:
        c, s = math.cos(yaw), math.sin(yaw)
        for i in range(count + 1):
            lateral = width * (2 * i / count - 1) - y
            lo, hi = 0.0, 6.0
            for origin, step, half in (
                (-x * c + lateral * s, c, length / 2),
                (x * s + lateral * c, -s, breadth / 2),
            ):
                if abs(step) < 1e-10:
                    if abs(origin) > half:
                        hi = -1.0
                        break
                else:
                    a, b = (-half - origin) / step, (half - origin) / step
                    lo, hi = max(lo, min(a, b)), min(hi, max(a, b))
            if lo <= hi:
                best = min(best, lo)
    return best


class Reflectometer:
    def configure(self, entity, sdf, ecm, event_mgr):
        from gz.sim8 import World, world_entity, Model, Link
        from gz.transport13 import Node
        from gz.msgs10.double_pb2 import Double

        self.world = World(world_entity(ecm))
        model = Model(entity)
        self.body = Link(model.canonical_link(ecm))
        self.front, self.width, _ = HULLS[
            "vacuum" if len(model.joints(ecm)) == 2 else "rover"
        ]
        self.node = Node()
        self.pub = self.node.advertise(TOPIC, Double)
        self.surfaces = json.loads(sdf.get_string("reflectors"))
        self.next = 0.0

    def pre_update(self, info, ecm):
        from gz.sim8 import Model, Link
        from gz.msgs10.double_pb2 import Double

        sim = info.sim_time.total_seconds()
        if sim < self.next:
            return
        self.next = sim + 0.02
        base = self.body.world_pose(ecm)
        boxes = []
        for name, length, breadth in self.surfaces:
            mid = self.world.model_by_name(ecm, name)
            if not mid:
                return
            pose = Link(Model(mid).canonical_link(ecm)).world_pose(ecm)
            p = base.rot().rotate_vector_reverse(pose.pos() - base.pos())
            boxes.append(
                (
                    p.x() - self.front,
                    p.y(),
                    pose.rot().yaw() - base.rot().yaw(),
                    length,
                    breadth,
                )
            )
        gap = trace(self.width, boxes)
        if not math.isfinite(gap):
            return
        msg = Double(data=max(0.0, round(gap + 0.012 * math.sin(37 * sim), 3)))
        msg.header.stamp.sec, msg.header.stamp.nsec = divmod(round(sim * 1e9), 10**9)
        self.pub.publish(msg)


def get_system():
    return Reflectometer()
