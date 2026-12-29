"""Idealized point instrument. Privileged link positions, no visual or collision dimensions."""

import json
import math

from bridge.geometry_v11 import HULLS
from bridge.scatter_v15 import MAX_BINS, RADIUS, STEP, TOPIC


def project(points, width, blind):
    nearest = math.inf
    for x, y, z in points:
        if not all(map(math.isfinite, (x, y, z))):
            return -1
        if z <= 0 or abs(y) > width + RADIUS or x < -RADIUS:
            continue
        if blind and x < 1.5:
            continue
        nearest = min(nearest, max(0.0, x))
    return math.floor(nearest / STEP) if nearest < STEP * MAX_BINS else -1


class Points:
    def configure(self, entity, sdf, ecm, event_mgr):
        from gz.msgs10.int32_pb2 import Int32
        from gz.sim8 import Model, World, world_entity, Link
        from gz.transport13 import Node

        self.node = Node()
        self.publisher = self.node.advertise(TOPIC, Int32)
        self.world = World(world_entity(ecm))
        model = Model(entity)
        self.body = Link(model.canonical_link(ecm))
        profile = "vacuum" if len(model.joints(ecm)) == 2 else "rover"
        self.front, self.width, _ = HULLS[profile]
        self.models = json.loads(sdf.get_string("sources"))
        self.blind = sdf.get_string("drop_near") == "yes"
        self.next = 0.0

    def reading(self, points, stamp):
        return project(points, self.width, self.blind)

    def pre_update(self, info, ecm):
        from gz.msgs10.int32_pb2 import Int32
        from gz.sim8 import Model, Link

        sim = info.sim_time.total_seconds()
        if sim < self.next:
            return
        self.next = sim + 0.02
        body = self.body.world_pose(ecm)
        sn, cs = math.sin(body.rot().yaw()), math.cos(body.rot().yaw())
        points = []
        for name in self.models:
            mid = self.world.model_by_name(ecm, name)
            if not mid:
                return
            pose = Link(Model(mid).canonical_link(ecm)).world_pose(ecm)
            delta = pose.pos() - body.pos()
            points.append(
                (
                    delta.x() * cs + delta.y() * sn - self.front,
                    delta.y() * cs - delta.x() * sn,
                    pose.pos().z(),
                )
            )
        stamp = round(sim * 1e9)
        msg = Int32(data=self.reading(points, stamp))
        msg.header.stamp.sec, msg.header.stamp.nsec = divmod(stamp, 10**9)
        self.publisher.publish(msg)


def get_system():
    return Points()
