"""Private synchronous Gazebo Sim bench. No transport drive topics or production adapters."""

import os
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from scripts.world_v11 import box, vacuum

ROOT = Path(__file__).resolve().parents[1]
STEP = 0.005
# Front clearance plane, track half-width, rolling radius, initial height, gravity.
BODIES = {
    "rover": (2.4, 1.4, 0.27, 0.011, 3.721),
    "vacuum": (0.17725, 0.20, 0.032, 0.050, 9.81),
    "cart": (0.26, 0.205, 0.055, 0.082, 9.81),
}


def world(profile, nonce):
    front, _width, _radius, z, g = BODIES[profile]
    model = ET.parse(ROOT / "simulation/models/perseverance/model.sdf").find("model")
    base = model.find("link[@name='base_link']")
    for e in base.findall("sensor"):
        base.remove(e)
    if profile == "vacuum":
        vacuum(model)
    else:
        for e in list(base):
            if e.tag in ("visual", "collision"):
                base.remove(e)
        if profile == "cart":
            for e in list(model):
                if e.tag in ("joint", "link") and e is not base:
                    model.remove(e)
            base.remove(base.find("inertial"))
            base.append(
                ET.fromstring(
                    "<inertial><mass>8</mass><inertia><ixx>0.12</ixx><iyy>0.20</iyy><izz>0.26</izz></inertia></inertial>"
                )
            )
            for side, sign in [("left", 1), ("right", -1)]:
                model.append(
                    ET.fromstring(
                        f'<link name="{side}"><pose>0 {sign * 0.175} -.027 0 0 0</pose><inertial><mass>.25</mass><inertia><ixx>.0002</ixx><iyy>.0004</iyy><izz>.0002</izz></inertia></inertial><collision name="wheel"><pose>0 0 0 1.570796327 0 0</pose><geometry><cylinder><radius>.055</radius><length>.035</length></cylinder></geometry></collision></link>'
                    )
                )
                model.append(
                    ET.fromstring(
                        f'<joint name="{side}_axle" type="revolute"><parent>base_link</parent><child>{side}</child><axis><xyz>0 1 0</xyz></axis></joint>'
                    )
                )
                base.append(
                    ET.fromstring(
                        f'<collision name="skid_{side}"><pose>{sign * 0.21} 0 -.061 0 0 0</pose><geometry><sphere><radius>.02</radius></sphere></geometry><surface><friction><ode><mu>.001</mu><mu2>.001</mu2></ode></friction></surface></collision>'
                    )
                )
        else:
            for link in model.findall("link"):
                if link is base:
                    continue
                x, y, h, *_ = map(float, link.findtext("pose").split())
                link.find("pose").text = f"{-y} {x} {h} 0 0 1.5707963267948966"
            base.find("inertial/pose").text = "0 0 .8 0 0 0"
        for kind in ("collision", "visual"):
            base.append(
                ET.fromstring(
                    f'<{kind} name="hull"><pose>0 0 {1.2 if profile == "rover" else 0.02} 0 0 0</pose><geometry><box><size>{2 * front} {1.7 if profile == "rover" else 0.30} {1.2 if profile == "rover" else 0.075}</size></box></geometry></{kind}>'
                )
            )
    for child in list(model):
        if child.tag not in ("inertial", "joint", "link"):
            model.remove(child)
    model.set("name", profile)
    ET.SubElement(model, "pose").text = f"0 0 {z} 0 0 0"
    scene = ET.fromstring(
        f'<sdf version="1.9"><world name="trial_{nonce}"><gravity>0 0 -{g}</gravity><physics name="dart" type="ignored"><max_step_size>{STEP}</max_step_size><real_time_factor>0</real_time_factor></physics><plugin filename="gz-sim-physics-system" name="gz::sim::systems::Physics"/></world></sdf>'
    )
    w = scene.find("world")
    w.append(box("ground", "25 25 .1", "0 0 -.05"))
    w.append(model)
    w.append(box("obstacle", ".18 .30 .4", f"{front + 4.09} 0 .2"))
    return ET.tostring(scene)


def simulate(profile, nonce, steps, before, after):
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
        path.write_bytes(world(profile, nonce))
        fixture = TestFixture(str(path))
        fixture.on_pre_update(pre)
        fixture.on_post_update(post)
        fixture.finalize()
        if not fixture.server().run(True, steps, False) or count != steps:
            raise RuntimeError("incomplete simulation")
