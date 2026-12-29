"""Check the four startup pilots separately from both repeat campaigns."""

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from repeat_v15 import ROOT, digest, read

from scripts import replay_v14, world_v14
from scripts.score_evidence import verify

PILOTS = ROOT / "reports/v15/pilots"


def inspect(folder=PILOTS):
    name = "pair_rover_visible_14"
    cfg = dict(dict(world_v14.scenarios())[name], name=name)
    with TemporaryDirectory() as work:
        world = digest(world_v14.world(Path(work), cfg))
        model = digest(Path(work) / "perseverance/model.sdf")
    seen = set()
    results = {}
    for method in ("serial", "paced", "light", "prime"):
        dist = Counter()
        files = {f: digest(ROOT / f) for f in world_v14.SOURCES}
        if method == "light":
            files["scripts/compact_v14.py"] = digest(ROOT / "scripts/compact_v14.py")
        driver = "primed" if method == "prime" else "serial"
        files[f"scripts/{driver}_v15.py"] = digest(folder / f"{method}.py.txt")
        for number in range(1, 4):
            path = folder / f"{method}-{number}.json.gz"
            d = read(path)
            sha = digest(path)
            verify(sha not in seen, "duplicate pilot")
            seen.add(sha)
            verify(
                d["environment"] == "Gazebo" and all(d[k] == v for k, v in cfg.items()),
                "wrong pilot",
            )
            verify(d["sha256"] == files, "pilot provenance")
            verify(
                (d["world_sha256"] == world) == (method in ("light", "prime"))
                and (d["model_sha256"] == model) == (method != "light"),
                "pilot variant",
            )
            if d["complete"] is False:
                dist["incomplete"] += 1
                continue
            verify(d["complete"] is True, "missing pilot status")
            try:
                cases = replay_v14.evaluate(d)["items"]
            except ValueError as exc:
                if str(exc) != "unverified depth frame":
                    raise
                dist[str(exc)] += 1
            else:
                verify(
                    [c["starts"] for c in cases] == [1, 0, 1]
                    and cases[1]["reason"] == "depth_corridor",
                    "changed pilot outcome",
                )
                dist["replayed"] += 1
        results[method] = dict(dist)
    return results


if __name__ == "__main__":
    print("Startup diagnostics only", inspect())
