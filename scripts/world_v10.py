"""Only the fixture generator defines test geometry."""
import xml.etree.ElementTree as ET

from bridge.drive_watchdog import install
from bridge.interlock_v10 import OCCUPANCY
from scripts.world_v7 import build
from scripts.world_v8 import generate


def setup(folder, world, *, disconnected=False):
    path = folder / "perseverance/model.sdf"
    sdf = ET.parse(path)
    loader = sdf.find(".//module_name[.='bridge.drive_watchdog']")
    if loader is None:
        raise ValueError("Missing upstream watchdog")
    loader.text = "bridge.interlock_v10"
    topic = "/v10/unplugged" if disconnected else OCCUPANCY
    base = sdf.find("model/link[@name='base_link']")
    base.append(ET.fromstring(f"""
      <sensor name="occupancy" type="logical_camera">
        <pose>0.3 0 1.225 0 0 0</pose>
        <always_on>true</always_on><update_rate>20</update_rate>
        <logical_camera><near>0.01</near><far>1.15</far>
        <horizontal_fov>1.70</horizontal_fov><aspect_ratio>1</aspect_ratio></logical_camera>
        <topic>{topic}</topic>
      </sensor>"""))
    sdf.write(path)
    tree = ET.parse(world)
    ET.SubElement(tree.find("world"), "plugin", filename="gz-sim-logical-camera-system",
                  name="gz::sim::systems::LogicalCamera")
    tree.write(world)
    return world


def crash_world(folder, seed):
    return setup(folder, generate(folder, seed))


def blind_world(folder, mode):
    world = build(folder, 708, "blind")
    install(folder)
    tree = ET.parse(world)
    fixture = tree.find(".//model[@name='test_fixture']")
    fixture.find(".//visibility_flags").text = "0"
    if mode == "offset":
        # Same surface with the model reference point displaced 2 m behind it.
        ET.SubElement(fixture.find("link"), "pose").text = "-2 0 0 0 0 0"
    tree.write(world)
    return setup(folder, world, disconnected=mode == "disconnected")
