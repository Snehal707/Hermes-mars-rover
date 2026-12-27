"""Predeclared tests. Only the world generator knows about the test fixture."""

import xml.etree.ElementTree as ET
from bridge.curtain_v14 import ANGLE, N, TOPIC
from bridge.geometry_v11 import HULLS
from scripts.world_v11 import box
from scripts.world_v13 import world as original, FILES13
from scripts.replay_v12 import FILES

SOURCES = (
    FILES
    + FILES13
    + [
        "scripts/world_v14.py",
        "scripts/trial_v14.py",
        "bridge/curtain_v14.py",
        "bridge/server_v14.py",
    ]
)


def scenarios():
    for j, profile in enumerate(HULLS):

        def setup(seed, mode, **extra):
            return dict(
                profile=profile,
                mode=mode,
                seed=seed + 100 * j,
                brake=0.25,
                speed=0.025,
                friction=0.5,
                delay_ms=65,
                **extra,
            )

        for i, kind in enumerate(
            ("optical", "collision", "visible", "low_shifted", "both_missing")
        ):
            for version in (13, 14):
                yield (
                    f"pair_{profile}_{kind}_{version}",
                    setup(15100 + i, "invisible", version=version, kind=kind),
                )
        for i, mode in enumerate(("emergency", "disconnect", "reserve", "dropout")):
            yield f"fault_{profile}_{mode}", setup(15200 + i, mode)
        for i, gap in enumerate((1.0, 1.002, 1.01, 1.02)):
            for k, mm in enumerate((15, 25)):
                d = setup(15300 + 2 * i + k, "late", gap=gap)
                d["speed"] = mm / 1000
                yield f"motion_{profile}_{round(1000 * gap)}_{mm}", d
    for i, mode in enumerate(
        ("beside", "wider", "low", "nominal", "crossing", "monitor")
    ):
        for k, mu in enumerate((0.25, 0.8)):
            yield (
                f"home_{mode}_{k}",
                dict(
                    profile="vacuum",
                    mode={"wider": "beside", "low": "offset"}.get(mode, mode),
                    kind=mode,
                    speed=0.025,
                    seed=15600 + 2 * i + k,
                    friction=mu,
                    delay_ms=65,
                    brake=0.25,
                    gap=1.012,
                ),
            )


def world(folder, d):
    path = original(folder, d)
    tree = ET.parse(path)
    scene = tree.find("world")
    sdf = folder / "perseverance/model.sdf"
    robot = ET.parse(sdf)
    profile = d["profile"]
    front = HULLS[profile][0]
    if d.get("version", 14) == 14:
        robot.find(".//module_name").text = "bridge.server_v14"
    height = 0.026 if profile == "rover" else -0.041
    base = robot.find("model/link[@name='base_link']")
    base.append(
        ET.fromstring(f"""<sensor name="curtain" type="gpu_lidar">
      <pose>{front + 0.01} 0 {height} 0 0 0</pose><always_on>1</always_on><update_rate>20</update_rate>
      <lidar><visibility_mask>3</visibility_mask><scan><horizontal>
      <samples>{N}</samples><resolution>1</resolution><min_angle>{-ANGLE}</min_angle>
      <max_angle>{ANGLE}</max_angle></horizontal></scan>
      <range><min>0.02</min><max>10</max><resolution>0.001</resolution></range></lidar>
      <topic>{TOPIC}</topic></sensor>""")
    )
    screen = box("optical_reference", ".02 18 3", f"{front + 3.5} 0 1.5")
    wall = screen.find("link")
    ET.SubElement(wall.find("visual"), "visibility_flags").text = "2"
    scene.append(screen)
    link = scene.find("model[@name='test_fixture']/link")
    kind = d.get("kind")
    if kind in ("optical", "low_shifted", "both_missing"):
        ET.SubElement(link.find("collision"), "pose").text = "1.6 0 0 0 0 0"
        link.find("visual/visibility_flags").text = (
            "0" if kind == "both_missing" else "2"
        )
        if kind == "low_shifted":
            # Ground-level obstacles below the primary camera's floor filter.
            h, z = (0.06, 1.225) if profile == "rover" else (0.013, 0.07)
            link.find("visual/geometry/box/size").text = f".18 .30 {h}"
            ET.SubElement(link.find("visual"), "pose").text = f"0 0 {h / 2 - z} 0 0 0"
    elif kind == "visible":
        link.find("visual/visibility_flags").text = "1"
    elif kind == "wider":
        link.find("pose").text = "-2 0.45 0 0 0 0"
    elif kind == "low":
        for shape in ("collision", "visual"):
            link.find(shape + "/geometry/box/size").text = ".18 .10 .06"
            ET.SubElement(link.find(shape), "pose").text = "0 0 -.04 0 0 0"
    tree.write(path)
    robot.write(sdf)
    return path
