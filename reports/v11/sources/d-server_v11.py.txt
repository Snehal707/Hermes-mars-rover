"""Gazebo-only interlock using actual collision bounds and measured wheel velocities."""
import itertools
import json
import math
import os
import time

from bridge.geometry_v11 import FEEDBACK, PREPARE, FRESH, HULLS, REST_SAMPLES, clearance, required
from bridge.interlock_v10 import ServerInterlock


def xyz(v):
    return (v.x(), v.y(), v.z())


def bounds(local, pose, body):
    from gz.math7 import Vector3d
    # Transform all eight corners, including link offsets, before projecting.
    origin = body.pos()
    axes = body.rot().inverse()
    corners = []
    for q in itertools.product(*zip(xyz(local.min()), xyz(local.max()))):
        p = pose.pos() + pose.rot().rotate_vector(Vector3d(*q))
        v = axes.rotate_vector(p-origin)
        corners.append((v.x(), v.y(), p.z()))
    return [list(map(op, zip(*corners))) for op in (min, max)]


class MeasuredDrive(ServerInterlock):
    def configure(self, entity, sdf, ecm, event_mgr):
        from gz.sim8 import Joint, Link, Model, World, world_entity
        from gz.msgs10.stringmsg_pb2 import StringMsg
        self.message_type = StringMsg
        self.robot = Model(entity)
        self.world = World(world_entity(ecm))
        self.body = Link(self.robot.canonical_link(ecm))
        self.body.enable_velocity_checks(ecm)
        self.wheels = [Joint(j) for j in self.robot.joints(ecm)]
        for j in self.wheels:
            j.enable_velocity_check(ecm)
        if len(self.wheels) not in (2, 6):
            raise ValueError("unsupported chassis")
        self.vacuum = len(self.wheels) == 2
        self.radius = .032 if self.vacuum else .27
        self.hull = HULLS["vacuum" if self.vacuum else "rover"]
        self.brake = float(os.environ["HERMES_SIM_DECEL"])
        self.request = ""
        self.phase = "idle"
        self.deadline = self.sample_time = self.target = self.next_sample = 0.
        self.risk = "geometry_missing"
        self.receipt = {}
        self.seq = 0
        self.previous = None
        self.still = 0
        self.started = self.zero = self.moved = None
        super().configure(entity, sdf, ecm, event_mgr)
        self.feedback = self.node.advertise(FEEDBACK, StringMsg)
        if not self.node.subscribe(StringMsg, PREPARE, self.prepare):
            raise RuntimeError("prepare subscription")

    def prepare(self, msg):
        with self.lock:
            try:
                req, speed, until = json.loads(msg.data)
                now = time.monotonic()
                if (not isinstance(req, str) or len(req) != 32 or not 0 < speed <= .15
                        or not now < until <= now+1. or self.lease.tripped or self.lease.speed
                        or self.phase in ("running", "braking") or self.still < REST_SAMPLES
                        or self.risk or now-self.sample_time > FRESH
                        or (self.receipt["gap"] is not None
                            and self.receipt["gap"] <= required(speed, self.brake))):
                    return
                self.request, self.target, self.deadline = req, speed, until
                self.phase = "prepared"
                self.started = self.zero = self.moved = None
            except (TypeError, ValueError):
                return

    def send(self, value):
        now = time.monotonic()
        if value:
            if (self.phase != "prepared" or self.target != value or now >= self.deadline or
                    self.risk or not 0 <= now-self.sample_time <= FRESH or
                    self.receipt["gap"] is not None and self.receipt["gap"] <= required(value, self.brake)):
                self.lease.tripped = True
                value = 0.
            else:
                self.phase = "running"
                self.started = now
                self.still = 0
        if value == 0 and self.phase in ("running", "prepared"):
            self.phase = "braking" if self.started else "idle"
            self.zero = now
            self.target = 0.
            self.still = 0
        super().send(value)

    def sample(self, ecm, sim):
        from gz.sim8 import Link, Model
        body = self.body.world_pose(ecm)
        velocity = self.body.world_linear_velocity(ecm)
        wheels = [j.velocity(ecm)[0]*self.radius for j in self.wheels]
        # Gazebo can retain the last nonzero velocity when a body sleeps.
        # Measure displacement at every physics sample as well as all wheel rates.
        x, y, z = xyz(body.pos())
        previous, self.previous = self.previous, (sim, x, y, z)
        if previous is None or sim <= previous[0]:
            raise ValueError("awaiting position baseline")
        vx, vy = (x-previous[1])/(sim-previous[0]), (y-previous[2])/(sim-previous[0])
        vz = (z-previous[3])/(sim-previous[0])
        if not all(map(math.isfinite, [*wheels, vx, vy, vz, *xyz(body.pos()), *xyz(velocity)])):
            raise ValueError("nonfinite physics")
        boxes = []
        pending = list(self.world.models(ecm))
        while pending:
            mid = pending.pop()
            if mid == self.robot.entity():
                continue
            other = Model(mid)
            pending.extend(other.models(ecm))
            for entity in other.links(ecm):
                link = Link(entity)
                if not link.collision_count(ecm) and not link.visual_count(ecm):
                    continue
                shape = link.compute_axis_aligned_box(ecm)
                if not shape or not link.collision_count(ecm):
                    raise ValueError("no collision geometry")
                boxes.append(bounds(shape, link.world_pose(ecm), body))
        gap = clearance(boxes, *self.hull)
        speed = max(math.hypot(vx, vy), *map(abs, wheels))
        limit = required(max(self.target, speed), self.brake)
        self.risk = "braking_boundary" if gap is not None and gap <= limit else None
        if sim < .8 or abs(vz) > .01:
            self.risk = "chassis_unsettled"
        self.still = self.still+1 if speed <= .001 and abs(vz) <= .001 else 0
        if self.phase == "running" and min(wheels) > .002 and vx > .002 and self.moved is None:
            self.moved = time.monotonic()
        if self.phase == "rest" and speed > .001:
            self.lease.tripped = True
        if self.phase == "braking" and self.still >= REST_SAMPLES:
            self.phase = "rest"
        self.receipt = dict(sim=sim, x=x, y=y, z=z, vx=vx, vy=vy, vz=vz, reported=[velocity.x(),velocity.y()],
                            wheels=wheels, gap=gap, limit=limit, target=self.target, still=self.still)
        self.sample_time = time.monotonic()

    def pre_update(self, info, ecm):
        if not self.active:
            return
        sim = info.sim_time.total_seconds()
        with self.lock:
            if sim >= self.next_sample:
                self.next_sample = sim + .005
                try:
                    self.sample(ecm, sim)
                except Exception as exc:
                    self.risk = "geometry_unavailable"
                    self.receipt = dict(sim=sim, failure=type(exc).__name__)
                    self.still = 0
                if self.lease.speed and self.risk:
                    self.lease.tripped = True
                self.seq += 1
                msg = self.message_type()
                msg.data = json.dumps(dict(self.receipt, seq=self.seq, at=time.monotonic(),
                    risk=self.risk, request=self.request, phase=self.phase, started=self.started,
                    moved=self.moved, zero=self.zero, tripped=self.lease.tripped), allow_nan=False)
                if not self.feedback.publish(msg):
                    self.lease.tripped = True
            if self.lease.speed and time.monotonic()-self.sample_time > FRESH:
                self.lease.tripped = True
        super().pre_update(info, ecm)

    def shutdown(self):
        if hasattr(self, "node"):
            self.node.unsubscribe(PREPARE)
        super().shutdown()


def get_system():
    return MeasuredDrive()
