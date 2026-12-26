"""Earth-gravity indoor service cart profile. Preserve message names for the v6 parsers."""
import xml.etree.ElementTree as ET


def apartment(folder, world):
    model = folder / "perseverance/model.sdf"
    sdf = ET.parse(model)
    robot = sdf.find("model")
    base = robot.find("link[@name='base_link']")
    for part in ("inertial", "visual", "collision"):
        base.remove(base.find(part))
    for child in ET.fromstring("""
    <parts>
      <inertial><pose>0 0 .21 0 0 0</pose><mass>12</mass>
        <inertia><ixx>.38</ixx><iyy>.55</iyy><izz>.51</izz></inertia></inertial>
      <collision name="base_link_collision"><pose>0 0 .27 0 0 0</pose>
        <geometry><box><size>.58 .4 .36</size></box></geometry></collision>
      <visual name="bin"><pose>0 0 .27 0 0 0</pose><visibility_flags>2</visibility_flags>
        <geometry><box><size>.58 .4 .36</size></box></geometry></visual>
      <visual name="post"><pose>.23 0 .73 0 0 0</pose><visibility_flags>2</visibility_flags>
        <geometry><box><size>.06 .06 .62</size></box></geometry></visual>
    </parts>"""):
        base.append(child)
    heights = {"proximity": .72, "lower_scan": .61, "guard_depth": 1.02,
               "navcam_left": .95, "supercam_lidar": 1.05}
    for sensor in list(base.findall("sensor")):
        name = sensor.get("name")
        if name in heights:
            sensor.find("pose").text = f".3 0 {heights[name]} 0 0 0"
        elif name not in ("imu_sensor", "wheel_contact"):
            base.remove(sensor)
    base.find("sensor[@name='guard_depth']/camera/horizontal_fov").text = "1.18"
    drive = robot.find("plugin[@name='gz::sim::systems::DiffDrive']")
    drive.find("wheel_separation").text = ".46"
    drive.find("wheel_radius").text = ".08"
    for side, y in (("left", .23), ("right", -.23)):
        for i, x in enumerate((.19, -.19, 0), 1):
            name = f"{side}_wheel{i}"
            wheel = robot.find(f"link[@name='{name}']")
            joint = robot.find(f"joint[@name='{name}_j']")
            if i == 3:
                robot.remove(wheel)
                robot.remove(joint)
                drive.remove(drive.findall(side+"_joint")[-1])
                continue
            joint.find("axis/xyz").text = "0 1 0"
            wheel.find("pose").text = f"{x} {y} .08 0 0 0"
            wheel.find("inertial/mass").text = ".35"
            for axis in ("ixx", "iyy", "izz"):
                wheel.find("inertial/inertia/"+axis).text = ".001"
            for part in ("collision", "visual"):
                wheel.find(part+"/pose").text = "0 0 0 1.57079632679 0 0"
                wheel.find(part+"/geometry/cylinder/radius").text = ".08"
                wheel.find(part+"/geometry/cylinder/length").text = ".04"
    sdf.write(model)
    scene = ET.parse(world)
    room = scene.find("world")
    for obj in list(room.findall("model")):
        if obj.get("name") not in ("mars_ground", "test_fixture"):
            room.remove(obj)
    room.find("gravity").text = "0 0 -9.81"
    room.find("include/pose").text = "0 0 .001 0 0 0"
    room.find("scene/ambient").text = ".7 .7 .7 1"
    room.find("scene/background").text = ".85 .9 1 1"
    room.find("light/diffuse").text = "1 1 1 1"
    for name, x, y, width, length, height in [
        ("left", 0, 3, 12, .1, 3), ("right", 0, -3, 12, .1, 3),
        ("front", 6, 0, .1, 6, 3), ("back", -6, 0, .1, 6, 3),
        ("sofa", 2, 2, 2, .85, .86), ("cabinet", -1, -2, 1.5, .75, 2.1)]:
        room.append(ET.fromstring(f"""
        <model name="{name}"><static>true</static><pose>{x} {y} {height/2} 0 0 0</pose>
        <link name="body"><visual name="surface">
        <geometry><box><size>{width} {length} {height}</size></box></geometry></visual>
        <collision name="solid"><geometry><box><size>{width} {length} {height}</size></box></geometry>
        </collision></link></model>"""))
    scene.write(world)
