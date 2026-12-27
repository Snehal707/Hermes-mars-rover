"""Create isolated v11 profiles. No changes to historical worlds or models."""
from copy import deepcopy
import xml.etree.ElementTree as ET

from bridge.drive_watchdog import OUTPUT
from scripts.world_v10 import blind_world

RADIUS = .3545/2
HEIGHT = .0998
WHEEL = .032
PROFILES = ("vacuum", "rover")


def box(name, size, pose):
    m = ET.fromstring(f"""<model name="{name}"><static>true</static><pose>{pose} 0 0 0</pose>
    <link name="shell"><collision name="solid"><geometry><box><size>{size}</size></box></geometry>
    </collision><visual name="face"><geometry><box><size>{size}</size></box></geometry>
    <material><ambient>0.18 0.34 0.45 1</ambient><diffuse>0.18 0.34 0.45 1</diffuse>
    </material></visual></link></model>""")
    return m


def vacuum(model):
    # Keep the historical middleware frame names so all original validators apply.
    base = model.find("link[@name='base_link']")
    for node in list(model):
        if node.tag in ("link", "joint") and node is not base:
            model.remove(node)
        if node.tag == "plugin" and node.get("name") not in (
                "gz::sim::systems::PythonSystemLoader", "gz::sim::systems::DiffDrive"):
            model.remove(node)
    for node in list(base):
        if node.tag != "sensor":
            base.remove(node)
    for item in ET.fromstring(f"""<body>
       <inertial><mass>3</mass><inertia><ixx>0.026</ixx><iyy>0.026</iyy><izz>0.047</izz></inertia></inertial>
       <collision name="body"><pose>0 0 0.004 0 0 0</pose>
       <geometry><cylinder><radius>{RADIUS}</radius><length>0.0918</length></cylinder></geometry></collision>
       <visual name="shell"><pose>0 0 0.004 0 0 0</pose><visibility_flags>2</visibility_flags>
       <geometry><cylinder><radius>{RADIUS}</radius><length>0.0918</length></cylinder></geometry>
       <material><diffuse>0.12 0.15 0.17 1</diffuse></material></visual></body>"""):
        base.append(item)
    for side, sign in (("left", 1), ("right", -1)):
        wheel = side+"_wheel"
        model.append(ET.fromstring(f"""<link name="{wheel}"><pose>0 {sign*.118} -0.0179 0 0 0</pose>
          <inertial><mass>0.12</mass><inertia><ixx>0.00004</ixx><iyy>0.00006</iyy><izz>0.00004</izz></inertia></inertial>
          <collision name="rubber"><pose>0 0 0 1.57079632679 0 0</pose>
          <geometry><cylinder><radius>{WHEEL}</radius><length>0.018</length></cylinder></geometry></collision>
          <visual name="tire"><pose>0 0 0 1.57079632679 0 0</pose><visibility_flags>2</visibility_flags>
          <geometry><cylinder><radius>{WHEEL}</radius><length>0.018</length></cylinder></geometry></visual></link>"""))
        model.append(ET.fromstring(f"""<joint name="{wheel}1_j" type="revolute">
          <parent>base_link</parent><child>{wheel}</child><axis><xyz>0 1 0</xyz></axis></joint>"""))
        base.append(ET.fromstring(f"""<collision name="skid_{side}"><pose>{sign*.126} 0 -0.0399 0 0 0</pose>
          <geometry><sphere><radius>0.01</radius></sphere></geometry>
          <surface><friction><ode><mu>0.001</mu><mu2>0.001</mu2></ode></friction></surface></collision>"""))
    drive = model.find("plugin[@name='gz::sim::systems::DiffDrive']")
    for side in ("left", "right"):
        for extra in drive.findall(f"{side}_joint")[1:]:
            drive.remove(extra)
    drive.find("wheel_radius").text = str(WHEEL)
    drive.find("wheel_separation").text = "0.236"
    for sensor in base.findall("sensor"):
        name = sensor.get("name")
        if name == "imu_sensor":
            continue
        if name not in ("navcam_left", "guard_depth", "supercam_lidar", "lower_scan", "proximity", "occupancy"):
            base.remove(sensor)
            continue
        sensor.find("pose").text = "0.175 0 0.04 0 0 0"
        if name == "guard_depth":
            sensor.find("camera/horizontal_fov").text = "0.15"
        if sensor.find("lidar") is not None:
            vertical = sensor.find("lidar/scan/vertical")
            vertical.find("min_angle").text = "-0.04"
            vertical.find("max_angle").text = "0.03"


def generate(folder, profile, brake=.5, fault="none", shift=2., visible=False):
    if profile not in PROFILES or brake not in (.25, .5) or fault not in (
            "none", "drive_unplugged", "visual_only", "feedback_unplugged"):
        raise ValueError("unknown profile")
    world = blind_world(folder, "hidden")
    tree = ET.parse(world)
    scene = tree.find("world")
    sdf = folder/"perseverance/model.sdf"
    robot = ET.parse(sdf)
    model = robot.find("model")
    model.find(".//module_name").text = "bridge.server_v11"
    drive = model.find("plugin[@name='gz::sim::systems::DiffDrive']")
    assert drive.find("topic").text == OUTPUT
    drive.find("min_linear_acceleration").text = str(-brake)
    if fault == "drive_unplugged":
        drive.find("topic").text = "/v11/disconnected"
    fixture = scene.find("model[@name='test_fixture']")
    link = fixture.find("link")
    if shift:
        ET.SubElement(link, "pose").text = f"{-shift} 0 0 0 0 0"
    fixture.find("pose").text = f"{4+shift} 0 1.225 0 0 0"
    if visible:
        link.find("visual/visibility_flags").text = "1"
    # Replace the infinite ground plane with a finite floor whose top is z=0.
    floor = scene.find("model[@name='mars_ground']")
    scene.remove(floor)
    scene.append(box("floor", "200 200 0.1", "0 0 -0.05"))
    if profile == "vacuum":
        vacuum(model)
        scene.find("gravity").text = "0 0 -9.81"
        scene.find("include/pose").text = "0 0 0.051 0 0 0"
        for item in list(scene.findall("model")):
            if item.get("name") not in ("floor", "test_fixture"):
                scene.remove(item)
        for name, dims, location in (
                ("north", "10 .1 2", "0 2 1"), ("south", "10 .1 2", "0 -2 1"),
                ("front", ".1 4 2", "5 0 1"), ("rear", ".1 4 2", "-5 0 1"),
                ("cabinet", "1.4 .6 .8", "1.3 1.6 .4"), ("leg", ".06 .06 .7", "1.1 -1.20 .35")):
            scene.append(box(name, dims, location))
        link.find("visual/geometry/box/size").text = "0.18 0.45 0.14"
        fixture.find("pose").text = f"{4+shift} 0 .07 0 0 0"
    else:
        model.find(".//sensor[@name='guard_depth']/pose").text = "2.4 0 1.25 0 0.05 0"
        # The archived wheel axes roll the base along -Y. Rotate the running gear
        # and shell 90 degrees so positive drive and the safety sensors face +X.
        for part in model.findall("link"):
            if part.get("name") == "base_link":
                for item in ("collision", "visual"):
                    ET.SubElement(part.find(item), "pose").text = "0 0 0 0 0 1.5707963267948966"
                part.find("inertial/pose").text = "0 0 0.8 0 0 1.5707963267948966"
            else:
                x, y, z, *_ = map(float, part.findtext("pose").split())
                part.find("pose").text = f"{-y} {x} {z} 0 0 1.5707963267948966"
    if fault != "visual_only":
        collision = ET.SubElement(link, "collision", name="surface")
        collision.append(deepcopy(link.find("visual/geometry")))
        if profile == "rover":
            # The historic fixture can overlap the large visual chassis. Isolate contact.
            collision.append(ET.fromstring("<surface><contact><collide_bitmask>0</collide_bitmask></contact></surface>"))
    robot.write(sdf)
    tree.write(world)
    return world
