"""Test apparatus on the obstacle model only. No access to the rover, gate or drive."""
import threading

PLACE = "/v12/test/fixture"
RECEIPT = "/v12/test/applied"


class Fixture:
    def configure(self, entity, sdf, ecm, event_mgr):
        from gz.sim8 import Model
        from gz.transport13 import Node
        from gz.msgs10.pose_pb2 import Pose
        self.model = Model(entity)
        self.node = Node()
        self.ack = self.node.advertise(RECEIPT, Pose)
        self.lock = threading.Lock()
        self.pending = None
        if not self.node.subscribe(Pose, PLACE, self.receive):
            raise RuntimeError("fixture channel")

    def receive(self, msg):
        with self.lock:
            self.pending = msg

    def pre_update(self, info, ecm):
        from gz.math7 import Pose3d
        with self.lock:
            msg, self.pending = self.pending, None
        if msg is not None:
            p = msg.position
            self.model.set_world_pose_cmd(ecm, Pose3d(p.x,p.y,p.z,0.,0.,0.))
            stamp = round(info.sim_time.total_seconds()*1e9)
            msg.header.stamp.sec, msg.header.stamp.nsec = divmod(stamp,10**9)
            self.ack.publish(msg)

    def shutdown(self):
        self.node.unsubscribe(PLACE)


def get_system():
    return Fixture()
