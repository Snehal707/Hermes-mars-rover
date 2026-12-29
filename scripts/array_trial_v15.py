"""Private array study. Identical inherited guards in all configurations."""

import json
import multiprocessing
import os
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import crosscheck_v15

FILES = crosscheck_v15.FILES + [
    "bridge/array_v15.py",
    "scripts/beam_v15.py",
    "scripts/array_trial_v15.py",
]


def scenarios():
    for key, cfg in crosscheck_v15.scenarios():
        yield key, dict(cfg, workers=0, omitted=False)
        if cfg["shift"] != 3.2:
            continue
        blind = f"{cfg['profile']}_omitted"
        yield blind, dict(cfg, name=blind, workers=0, omitted=True)
        if cfg["profile"] == "rover":
            for delay in (25, 65, 110):
                for workers in (0, 2):
                    name = f"loss_{delay}_{workers}"
                    yield (
                        name,
                        dict(
                            cfg,
                            name=name,
                            mode="monitor",
                            delay_ms=delay,
                            workers=workers,
                            omitted=False,
                        ),
                    )


def world(folder, cfg):
    path = crosscheck_v15.world(folder, cfg)
    scene = ET.parse(path)
    if cfg["omitted"]:
        link = scene.find("world/model[@name='test_fixture']/link")
        link.remove(link.find("visual"))
        scene.write(path)
    boxes = []
    for model in scene.findall("world/model"):
        links = model.findall("link")
        if len(links) != 1:
            continue
        for visual in links[0].findall("visual"):
            box = visual.findtext("geometry/box/size")
            if box and visual.find("pose") is None:
                boxes.append([model.get("name"), *map(float, box.split())])
    sdf = folder / "perseverance/model.sdf"
    tree = ET.parse(sdf)
    module = tree.find(".//module_name")
    if module.text != "bridge.crosscheck_v15":
        raise ValueError("controller mismatch")
    module.text = "bridge.array_v15"
    plugin = ET.SubElement(
        tree.find("model"),
        "plugin",
        filename="gz-sim-python-system-loader-system",
        name="gz::sim::systems::PythonSystemLoader",
    )
    ET.SubElement(plugin, "module_name").text = "scripts.beam_v15"
    ET.SubElement(plugin, "boxes").text = json.dumps(boxes)
    tree.write(sdf)
    return path


def compute(pipe):
    """A bounded, local CPU load with no sensor or command connections."""
    start = time.monotonic()
    cpu = time.process_time()
    pipe.send(start)
    while not pipe.poll() and time.monotonic() - start < 90:
        sum(i * i for i in range(8000))
    pipe.send(
        {"begin": start, "end": time.monotonic(), "cpu": time.process_time() - cpu}
    )


def measured_run(stack, d, link):
    from scripts.trial_v13 import run

    ctx = multiprocessing.get_context("spawn")
    children = []
    d["workload"] = []
    try:
        for _ in range(d["workers"]):
            parent, child = ctx.Pipe()
            process = ctx.Process(target=compute, args=(child,), daemon=True)
            process.start()
            child.close()
            children.append((process, parent))
            if not parent.poll(10):
                raise RuntimeError("load startup")
            parent.recv()
        run(stack, d, link)
    finally:
        for process, pipe in children:
            try:
                if process.is_alive():
                    pipe.send(True)
                if pipe.poll(3):
                    d["workload"].append(pipe.recv())
            except (BrokenPipeError, EOFError):
                pass
            finally:
                pipe.close()
                process.join(2)
                if process.is_alive():
                    process.terminate()
                    process.join(2)
        if len(d["workload"]) != d["workers"]:
            raise RuntimeError("load measurement missing")


if __name__ == "__main__":
    from loss_v11 import record

    output, key = sys.argv[1:]
    cfg = dict(scenarios())[key]
    os.environ.update(HERMES_FAN_SEED=str(cfg["seed"]), HERMES_FAN_LOSS="0")
    record(Path(output), cfg, FILES, world, measured_run)
