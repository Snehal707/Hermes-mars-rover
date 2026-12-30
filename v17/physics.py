"""Private Gazebo v16 harness with one render topic per world."""

import os
import tempfile
from pathlib import Path

from v16.fixture import BODIES
from v17.sensor import scene


def simulate(profile, nonce, steps, before, after, hidden=False):
    if os.getenv("GZ_IP") != "127.0.0.1" or not os.getenv(
        "GZ_PARTITION", ""
    ).startswith("verified_v16_"):
        raise RuntimeError("private Gazebo partition required")
    from gz.math7 import Pose3d
    from gz.sim8 import Joint, Link, Model, TestFixture, World, world_entity

    front, _width, radius, _z, gravity = BODIES[profile]
    joints = []
    body = target = prop = None
    count = 0

    def pre(info, ecm):
        nonlocal body, target, prop
        if body is None:
            w = World(world_entity(ecm))
            m = Model(w.model_by_name(ecm, profile))
            target = Model(w.model_by_name(ecm, "obstacle"))
            prop = Link(target.canonical_link(ecm))
            body = Link(m.canonical_link(ecm))
            body.enable_velocity_checks(ecm)
            for j in m.joints(ecm):
                wheel = Joint(j)
                wheel.enable_velocity_check(ecm)
                joints.append(wheel)
            if (
                len(joints) != (6 if profile == "rover" else 2)
                or abs(w.gravity(ecm).z() + gravity) > 1e-5
            ):
                raise ValueError("body")
        v, x, y = before(count)
        if not 0 <= v <= 0.025:
            raise ValueError("speed")
        target.set_world_pose_cmd(ecm, Pose3d(front + x + 0.09, y, 0.2, 0, 0, 0))
        for j in joints:
            j.set_velocity(ecm, [v / radius])

    def post(info, ecm):
        nonlocal count
        pos = body.world_pose(ecm).pos()
        vel = body.world_linear_velocity(ecm)
        obs = prop.world_pose(ecm).pos()
        shape = prop.compute_axis_aligned_box(ecm)
        after(
            count,
            info.sim_time.total_seconds(),
            pos.x(),
            pos.y(),
            vel.x(),
            vel.y(),
            vel.z(),
            [j.velocity(ecm)[0] * radius for j in joints],
            obs.x() - front - 0.09,
            obs.y(),
            obs.x() + shape.min().x() - front,
            obs.y() + shape.min().y(),
            obs.y() + shape.max().y(),
        )
        count += 1

    with tempfile.TemporaryDirectory() as home:
        path = Path(home) / "world.sdf"
        path.write_bytes(scene(profile, nonce, hidden))
        fixture = TestFixture(str(path))
        fixture.on_pre_update(pre)
        fixture.on_post_update(post)
        fixture.finalize()
        if not fixture.server().run(True, steps, False) or count != steps:
            raise RuntimeError("incomplete simulation")
