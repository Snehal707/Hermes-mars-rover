"""Simulated cooperative range transducer. Publishes only a noisy scalar and time.

Endpoint locations are Gazebo link poses. No collision or visual shapes,
scripts, requested placements, tickets or command messages are consulted.
"""

import math
from bridge.tag_v14 import TOPIC, ERROR
from bridge.geometry_v11 import HULLS


class Transmitter:
    def configure(self, entity, sdf, ecm, event_mgr):
        from gz.sim8 import World, world_entity, Link, Model
        from gz.transport13 import Node
        from gz.msgs10.double_pb2 import Double

        self.world = World(world_entity(ecm))
        self.marker = Link(Model(entity).canonical_link(ecm))
        self.node = Node()
        self.publisher = self.node.advertise(TOPIC, Double)
        self.next = 0.0
        self.origin = None

    def pre_update(self, info, ecm):
        from gz.sim8 import Model, Link
        from gz.math7 import Vector3d
        from gz.msgs10.double_pb2 import Double

        sim = info.sim_time.total_seconds()
        if sim < self.next:
            return
        self.next = sim + 0.02
        mid = self.world.model_by_name(ecm, "perseverance")
        if not mid:
            return
        robot = Model(mid)
        vacuum = len(robot.joints(ecm)) == 2
        front = HULLS["vacuum" if vacuum else "rover"][0]
        body = Link(robot.canonical_link(ecm)).world_pose(ecm)
        target = self.marker.world_pose(ecm)
        receiver = body.pos() + body.rot().rotate_vector(
            Vector3d(front, 0, 0.02 if vacuum else 1.215)
        )
        emitter = target.pos() + target.rot().rotate_vector(Vector3d(-0.09, 0, 0))
        if self.origin is None:
            self.origin = receiver.x()
        if self.silent(receiver.x() - self.origin):
            return
        value = (receiver - emitter).length() + ERROR * 0.95 * math.sin(49 * sim)
        msg = Double(data=max(0.0, value))
        msg.header.stamp.sec, msg.header.stamp.nsec = divmod(round(sim * 1e9), 10**9)
        self.publisher.publish(msg)

    def silent(self, travel):
        return False


def get_system():
    return Transmitter()
