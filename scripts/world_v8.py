"""Predeclared, balanced set of v8 monitor-loss conditions."""
import random
import xml.etree.ElementTree as ET

from bridge.drive_watchdog import install
from scripts.world_v7 import build

SEEDS = range(1000, 1100)
SPEEDS = (.08, .10, .12, .15)
FRICTION = (.25, .8)


def plan(seed):
    if seed not in SEEDS:
        raise ValueError("unknown seed")
    rng = random.Random(seed)
    return dict(seed=seed, speed=SPEEDS[seed % 4], friction=FRICTION[(seed // 4) % 2],
                delay_ms=rng.randrange(100), light=round(rng.uniform(.55, 1.), 4),
                distance=round(rng.uniform(2.5, 4.), 4), offset=round(rng.uniform(-.45, .45), 4))


def generate(folder, seed):
    config = plan(seed)
    world = build(folder, seed)
    tree = ET.parse(world)
    ground = tree.find("world/model[@name='mars_ground']/link/collision/surface/friction/ode")
    for axis in ("mu", "mu2"):
        ground.find(axis).text = str(config["friction"])
    tree.find("world/light/diffuse").text = " ".join(
        str(round(v * config["light"], 5)) for v in (.9, .7, .5)) + " 1"
    target = tree.find("world/model[@name='test_fixture']/pose")
    target.text = f"{config['distance']} {config['offset']} 1.225 0 0 0"
    tree.write(world)
    install(folder)
    return world
