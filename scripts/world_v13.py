"""Frozen scenario allocation and visual instrumentation for v13."""

import random
import xml.etree.ElementTree as ET
from scripts.world_v8 import plan, SEEDS
from scripts.world_v12 import world as baseline
from bridge.geometry_v11 import HULLS
from bridge.perception_v12 import MOUNTS

FILES13 = [
    "bridge/server_v13.py",
    "bridge/supervisor_v13.py",
    "bridge/ranging_v13.py",
    "scripts/world_v13.py",
    "scripts/trial_v13.py",
]


def scenarios():
    for seed in SEEDS:
        p = plan(seed)
        p.update(
            speed=(0.015, 0.019, 0.022, 0.025)[seed % 4],
            mode="monitor",
            profile="rover",
        )
        yield f"loss{seed}", p
    for group, n in (("dynamic", 50), ("control", 30), ("vacuum", 30), ("fault", 6)):
        for i in range(n):
            seed = (
                13000 + 100 * ("dynamic", "control", "vacuum", "fault").index(group) + i
            )
            rng = random.Random(seed)
            p = dict(
                profile="vacuum" if group == "vacuum" else "rover",
                seed=seed,
                friction=rng.choice((0.25, 0.5, 0.8)),
                light=round(rng.uniform(0.65, 1), 4),
                speed=rng.choice((0.015, 0.020, 0.025)),
                delay_ms=rng.randrange(60),
            )
            if group == "dynamic":
                p.update(
                    mode="crossing" if i % 2 else "late", grade=(0, 2, -2, 5, -5)[i % 5]
                )
            elif group == "control":
                p.update(
                    mode=("nominal", "invisible", "offset", "edge", "shoulder")[i % 5]
                )
                if p["mode"] == "shoulder":
                    p.update(speed=0.015)
            elif group == "fault":
                p.update(
                    mode=(
                        "disconnect",
                        "emergency",
                        "reserve",
                        "reverse",
                        "turn",
                        "dropout",
                    )[i]
                )
            else:
                p.pop("light")
                p.update(
                    mode=(
                        "nominal",
                        "late",
                        "crossing",
                        "invisible",
                        "monitor",
                        "beside",
                        "offset",
                        "emergency",
                        "dropout",
                        "reserve",
                    )[i % 10]
                )
            if p["mode"] in ("late", "crossing"):
                p.update(
                    gap=(1.0, 1.002, 1.01, 1.02, 1.05)[(i // 2) % 5]
                    if p["mode"] == "late"
                    else (0.93, 1.012, 1.02, 1.035, 1.06)[(i // 2) % 5]
                )
            yield f"{group}{i:02}", p
    for i, mode in enumerate(
        ("crossing", "late", "invisible", "emergency", "monitor", "nominal")
    ):
        yield (
            f"film{i}",
            dict(
                mode=mode,
                profile="rover",
                speed=0.025,
                gap=1.02 if i else 1.012,
                seed=14000 + i,
                film=True,
                delay_ms=250,
            ),
        )


def config(name):
    return dict(name=name, brake=0.25, **dict(scenarios())[name])


def world(folder, d):
    path = baseline(folder, d)
    sdf = folder / "perseverance/model.sdf"
    robot = ET.parse(sdf)
    robot.find(".//module_name").text = "bridge.server_v13"
    tree = ET.parse(path)
    scene = tree.find("world")
    if "distance" in d:
        x = HULLS[d["profile"]][0] + 2 + d["distance"]
        scene.find(
            "model[@name='test_fixture']/pose"
        ).text = f"{x} {d['offset']} 1.225 0 0 0"
    if "light" in d:
        scene.find("light/diffuse").text = (
            " ".join(str(round(v * d.get("light", 1), 5)) for v in (0.9, 0.7, 0.5))
            + " 1"
        )
    if d["profile"] == "rover":
        for tag in ("ambient", "diffuse"):
            scene.find(
                "model[@name='floor']/link/visual/material/" + tag
            ).text = ".57 .24 .105 1"
    else:
        mu = d["friction"]
        floor = scene.find("model[@name='floor']/link/collision")
        floor.append(
            ET.fromstring(
                f"<surface><friction><ode><mu>{mu}</mu><mu2>{mu}</mu2></ode></friction></surface>"
            )
        )
    if d.get("film"):
        base = robot.find("model/link[@name='base_link']")
        for name, pose, fov, mask in (
            ("rgb", "2.4 0 1.25 0 0 0", MOUNTS["rover"][0], 4294967293),
            ("external", "5.5 -6 4.2 0 .42 2.2", 1.16, 4294967295),
        ):
            base.append(
                ET.fromstring(f"""
              <sensor name="{name}" type="camera"><pose>{pose}</pose>
                <always_on>1</always_on><update_rate>20</update_rate>
                <camera name="{name}"><visibility_mask>{mask}</visibility_mask>
                <horizontal_fov>{fov}</horizontal_fov>
                <image><width>640</width><height>384</height><format>R8G8B8</format></image>
                <clip><near>.02</near><far>100</far></clip></camera><topic>/v13/{name}</topic>
              </sensor>""")
            )
    robot.write(sdf)
    tree.write(path)
    return path
