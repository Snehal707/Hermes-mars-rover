"""Generate the isolated profile without changing the historical SDF files."""
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

from bridge.guard_v7 import ACTUATOR, SCANNER

ROOT = Path(__file__).resolve().parents[1]


def build(folder, seed, fault="none"):
    model = folder / "perseverance"
    shutil.copytree(ROOT / "simulation/models/perseverance", model)
    sdf = ET.parse(model / "model.sdf")
    base = sdf.find("model/link[@name='base_link']")
    sensor = ET.fromstring(f"""
      <sensor name="proximity" type="gpu_lidar">
        <pose>0.3 0 1.34 0 0 0</pose>
        <always_on>1</always_on><update_rate>20</update_rate>
        <lidar><visibility_mask>4294967293</visibility_mask>
        <scan>
          <horizontal><samples>81</samples><resolution>1</resolution>
          <min_angle>-0.85</min_angle><max_angle>0.85</max_angle></horizontal>
          <vertical><samples>3</samples><resolution>1</resolution>
          <min_angle>-0.33</min_angle><max_angle>0.03</max_angle></vertical>
        </scan>
        <range><min>0.05</min><max>20</max><resolution>0.005</resolution></range>
        </lidar><topic>{SCANNER}</topic>
      </sensor>""")
    if fault == "disconnected":
        sensor.find("topic").text = "/v7/disconnected"
    if fault == "blind":
        sensor.find("lidar/visibility_mask").text = "4294967289"
    base.append(sensor)
    sdf.find("model/plugin[@name='gz::sim::systems::DiffDrive']/topic").text = ACTUATOR
    sdf.write(model / "model.sdf")
    world = ET.parse(ROOT / "simulation/worlds/mars_terrain.sdf")
    target = ET.fromstring("""
      <model name="test_fixture"><static>true</static><pose>4 0 1.225 0 0 0</pose>
      <link name="body"><visual name="obstacle">
      <geometry><box><size>0.18 0.45 1.85</size></box></geometry>
      <material><diffuse>1 0.3 0 1</diffuse></material></visual></link></model>""")
    visual = target.find("link/visual")
    if fault == "blind":
        ET.SubElement(visual, "visibility_flags").text = "4"
    if 800 <= seed < 810:
        visual.find("geometry/box/size").text = "0.12 0.12 1.85"
    if 810 <= seed < 820:
        world.find("world/scene/ambient").text = "0.10 0.10 0.10 1"
        world.find("world/light/diffuse").text = "0.32 0.32 0.32 1"
    world.find("world").append(target)
    output = folder / "test.sdf"
    world.write(output)
    return output
