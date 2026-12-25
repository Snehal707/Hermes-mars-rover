"""Render a separate Gazebo establishing shot for the film. No motion authority."""
import argparse
import base64
import json
import os
from pathlib import Path
import secrets
import subprocess
import time

from PIL import Image
from validate_gazebo_safety import ROOT, WORLD, process, world_service


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    os.chdir(ROOT)
    os.environ.update(GZ_PARTITION="film_" + secrets.token_hex(16), GZ_IP="127.0.0.1",
                      GZ_SIM_RESOURCE_PATH=str(ROOT / "simulation/models"))
    os.environ.pop("HERMES_SAFETY_OPERATOR_TOKEN", None)
    camera = """<sdf version='1.9'><model name='film_camera'><static>true</static>
    <pose>4.2 -4.7 2.6 0 0.22 2.30</pose><link name='rig'>
    <sensor name='exterior' type='camera'><always_on>1</always_on><update_rate>5</update_rate>
    <camera name='exterior'><horizontal_fov>1.00</horizontal_fov>
    <image><width>1600</width><height>900</height><format>R8G8B8</format></image>
    <clip><near>0.05</near><far>500</far></clip></camera>
    <topic>/film/exterior</topic></sensor></link></model></sdf>"""
    with process("gz", "sim", "-s", "-r", "--headless-rendering", WORLD, stdout=subprocess.DEVNULL):
        subprocess.run(["gz", "topic", "-e", "-n", "1", "-t", "/rover/odometry"],
                       stdout=subprocess.DEVNULL, timeout=45, check=True)
        time.sleep(3)
        world_service("create", "EntityFactory", "sdf: " + json.dumps(camera))
        out = subprocess.check_output(["gz", "topic", "-e", "-n", "1", "-t", "/film/exterior",
                                       "--json-output"], timeout=30)
        data = json.loads(out)
        Image.frombytes("RGB", (1600, 900), base64.b64decode(data["data"])).save(args.output)


if __name__ == "__main__":
    main()
