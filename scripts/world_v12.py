"""Generated terrain-frame worlds for the v12 straight travel study."""
import math
import xml.etree.ElementTree as ET

from bridge.geometry_v11 import HULLS
from bridge.perception_v12 import TOPIC, WIDTH, HEIGHT, MOUNTS
from scripts.world_v11 import generate, box


def scenarios():
    for profile in HULLS:
        for mode in ("fixed","reserve","offset","edge","beside","invisible","monitor","disconnect","emergency"):
            yield f"{profile}_{mode}", dict(profile=profile, mode=mode)
        for mm in (1050,1020,1010,1002,1000):
            yield f"{profile}_late_{mm}", dict(profile=profile, mode="late", gap=mm/1000)
    for angle in (-5,-2,2,5):
        for mu in (.12,.8):
            yield f"grade_{angle:+d}_{round(100*mu)}",dict(profile="rover",mode="late",
                grade=angle,friction=mu,gap=1.02)
    for mode in ("rock","shoulder","dark","occlusion","step","crossing","turn","reverse","slow","partial","unplugged"):
        yield f"rover_{mode}",dict(profile="rover",mode=mode)
    for i in range(1,4):
        yield f"vacuum_retry_{i}",dict(profile="vacuum",mode="edge")


def config(name):
    return dict(name=name,brake=.25, **dict(scenarios())[name])


def world(folder,d):
    profile, mode = d["profile"],d["mode"]
    vacuum = profile == "vacuum"
    path = generate(folder, profile, d["brake"], shift=2., visible=mode!="invisible")
    sdf = folder/"perseverance/model.sdf"
    robot = ET.parse(sdf)
    robot.find(".//module_name").text = "bridge.server_v12"
    base = robot.find("model/link[@name='base_link']")
    front, half, _ = HULLS[profile]
    fov, mount, *_ = MOUNTS[profile]
    hz = 3 if mode == "slow" else 20
    topic = "/v12/test/disconnected" if mode == "unplugged" else TOPIC
    base.append(ET.fromstring(f"""
      <sensor name="wide" type="depth_camera">
        <pose>{front} 0 {mount} 0 0 0</pose>
        <always_on>1</always_on><update_rate>{hz}</update_rate>
        <camera name="wide"><visibility_mask>4294967293</visibility_mask>
          <horizontal_fov>{fov}</horizontal_fov>
          <image><width>{WIDTH}</width><height>{HEIGHT}</height><format>R_FLOAT32</format></image>
          <clip><near>0.02</near><far>10</far></clip>
        </camera><topic>{topic}</topic>
      </sensor>"""))
    tree = ET.parse(path)
    scene = tree.find("world")
    target = scene.find("model[@name='test_fixture']")
    target.append(ET.fromstring("""<plugin filename="gz-sim-python-system-loader-system"
        name="gz::sim::systems::PythonSystemLoader"><module_name>scripts.fixture_v12</module_name></plugin>"""))
    z = .07 if vacuum else 1.225
    target.find("pose").text = f"{front+4.5} 0 {z} 0 0 0"
    if mode == "fixed":
        x = front+2+.09+1.022+MOUNTS[profile][-1]
        target.find("pose").text = f"{x} 0 {z} 0 0 0"
    if not vacuum:
        theta = math.radians(d.get("grade",0))
        # Use a terrain-aligned frame. Positive pitch is uphill along +X.
        scene.find("gravity").text = f"{-3.721*math.sin(theta)} 0 {-3.721*math.cos(theta)}"
        mu = d.get("friction", .8)
        floor = scene.find("model[@name='floor']/link/collision")
        floor.append(ET.fromstring(f"<surface><friction><ode><mu>{mu}</mu><mu2>{mu}</mu2></ode></friction></surface>"))
    if mode in ("rock","shoulder","step"):
        # These obstacles use physical collisions. The insertion fixture retains its v11 settings.
        if mode == "step":
            scene.append(box("ledge","0.35 3.0 .09", f"{front+.88} 0 .045"))
        else:
            x, y = front+1., half+.5 if mode=="shoulder" else 0.
            rock = box("outcrop",".44 .45 .38",f"{x} {y} .19")
            rock.find("pose").text = f"{x} {y} .19 .1 .2 .4"
            scene.append(rock)
    if mode == "partial":
        # Obstruct the lower outer field while staying outside the travel corridor.
        scene.append(box("berm",".5 .55 .35",f"{front+.72} 1.86 .175"))
    if mode == "dark":
        scene.find("scene/ambient").text = "0.03 0.02 0.01 1"
        scene.find("light/diffuse").text = "0.01 0.01 0.01 1"
    if mode == "occlusion":
        # Only an optical occluder attached to the robot, outside external AABB checks.
        base.append(ET.fromstring(f"""<visual name="lens_cover"><pose>{front+.045} 0 {mount} 0 0 0</pose>
          <geometry><box><size>0.01 .4 .4</size></box></geometry></visual>"""))
    robot.write(sdf)
    tree.write(path)
    return path
