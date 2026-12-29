"""Fresh private Gazebo repetitions. One slot per distinct declared input."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import (
    bench_v14,
    campaign_v7,
    campaign_v11,
    campaign_v12,
    delay_plan,
    stopping_v11,
    tagged_v14,
    world_v8,
    world_v12,
    world_v13,
    world_v14,
)


def plans():
    def case(v, key, driver, *args, source=None, ui=False, compressed=False):
        return {
            "version": v,
            "key": f"v{v}/{key}",
            "driver": driver,
            "args": list(map(str, args)),
            "source": source,
            "ui": ui,
            "compressed": compressed,
        }

    from scripts.study_v15 import scenarios as sensor_trials

    for name, _ in sensor_trials():
        yield case(15, "trials/" + name, "study_v15", "OUT", name, compressed=True)
    for v in range(1, 7):
        hist = ROOT / "reports" / f"v{v}"
        live = (
            sorted(hist.glob("live*.json"))
            if v > 1
            else [ROOT / "reports/gazebo_safety_1.json"]
        )
        selected = {}
        for path in live:
            d = json.loads(path.read_bytes())
            selected[json.dumps(d["sha256"], sort_keys=True)] = path
        for i, p in enumerate(selected.values()):
            yield case(
                v,
                "live" + str(i + 1),
                "validate_gazebo_safety",
                "--output",
                "OUT",
                source=str(p.relative_to(ROOT)),
            )
        if v in (2, 3, 4, 5):
            for p in sorted(hist.glob("*.json")):
                if not p.name.startswith(
                    ("seed-", "repeat-", "focus-", "baseline", "pilot")
                ):
                    continue
                d = json.loads(p.read_bytes())
                if not d.get("complete") and not (
                    v == 5 or (v == 4 and p.name == "seed-707.json")
                ):
                    continue
                args = ["--seed", d["seed"], "--output", "OUT"]
                if d.get("baseline"):
                    args.extend(("--v1-zip", "BASE", "--count", 1))
                if p.name.startswith("focus"):
                    args.extend(("--start", 10, "--count", 5))
                yield case(
                    v, p.stem, "validate_missed", *args, source=str(p.relative_to(ROOT))
                )
        if v == 5:
            yield case(
                v,
                "stopping",
                "validate_stopping",
                "--output",
                "OUT",
                source="reports/v5/stopping1.json",
            )
        if v in (2, 4, 5, 6):
            p = max(hist.glob("handoff*.json"))
            yield case(
                v,
                "handoff",
                "validate_handoff",
                "--output",
                "OUT",
                source=str(p.relative_to(ROOT)),
                ui=True,
            )
    for seed in range(707, 757):
        yield case(
            6,
            f"worlds/{seed}",
            "validate_missed",
            "--seed",
            seed,
            "--campaign",
            "--output",
            "OUT",
        )
    for group, items in [
        ("main", [(s, "none") for s in campaign_v7.SEEDS]),
        ("stress", campaign_v7.STRESS),
        ("indoor", [(s, "none") for s in campaign_v7.HOME]),
    ]:
        for seed, fault in items:
            yield case(7, f"{group}/{seed}", "trial_v7", "OUT", seed, "--fault", fault)
    for delay in (0, 30, 65):
        for label, opts in [("stock", ()), ("leased", ("--protected",))]:
            yield case(7, f"loss/{label}-{delay}", "monitor_loss", "OUT", delay, *opts)
    for v in [7, 8, 9]:
        yield case(
            v,
            "operator",
            "validate_operator_v7" if v == 7 else "validate_operator_v8",
            "OUT",
            *(["--check-alerts"] if v == 9 else []),
            source=f"reports/v{v}/" + ("browser/" if v == 9 else "") + "operator.json",
            ui=True,
        )
    for mode in ("original", "level", "raised", "substitute", "hidden"):
        yield case(
            8,
            "perception/" + mode,
            "perception_v8",
            "OUT",
            mode,
            source=f"reports/v8/perception/{mode}-1.json",
        )
    for v in (8, 9, 10):
        for seed in delay_plan.SEEDS if v == 9 else world_v8.SEEDS:
            yield case(
                v,
                f"worlds/{seed}",
                "trial_delay" if v == 9 else f"trial_v{v}",
                "OUT",
                seed,
            )
    for mode in ("hidden", "offset", "disconnected", "intrusion"):
        for seed in (851, 852):
            yield case(
                10, f"perception/{mode}-{seed}", "visibility_v10", "OUT", mode, seed
            )
    for key, (profile, mode, speed, brake, seed) in campaign_v11.plan():
        yield case(
            11,
            "worlds/" + key,
            "trial_v11",
            "OUT",
            profile,
            mode,
            "--brake",
            brake,
            "--speed",
            speed,
            "--seed",
            seed,
            source=f"reports/v11/worlds/{key}-1.json",
        )
    for name, cfg in stopping_v11.conditions():
        yield case(
            11,
            "fixed/" + name,
            "stopping_v11",
            "FOLDER",
            "--one",
            name,
            source=f"reports/v11/fixed/{name}-1.json",
        )
    # Include the different pilot and shutdown implementations. Repeated
    # attempts of the same scenario and source use a single condition.
    for sub in ("pilots", "rechecks", "teardown"):
        seen = set()
        for p in sorted((ROOT / "reports/v11" / sub).glob("*.json")):
            d = json.loads(p.read_bytes())
            ref = str(p.relative_to(ROOT))
            key = p.stem if sub == "pilots" else p.stem.rsplit("-", 1)[0]
            if key in seen:
                continue
            seen.add(key)
            if d["mode"] == "fixed":
                yield case(
                    11,
                    sub + "/" + key,
                    "stopping_v11",
                    "FOLDER",
                    "--one",
                    key,
                    source=ref,
                )
            else:
                yield case(
                    11,
                    sub + "/" + key,
                    "trial_v11",
                    "OUT",
                    d["profile"],
                    d["mode"],
                    "--brake",
                    d["brake"],
                    "--speed",
                    d["speed"],
                    "--seed",
                    d["seed"],
                    source=ref,
                )
    for seed in world_v8.SEEDS:
        yield case(12, f"loss/{seed}", "loss_v11", "OUT", seed, compressed=True)
    for group, ids in [
        ("terrain", dict(world_v12.scenarios())),
        ("isolated", campaign_v12.REPEATS),
    ]:
        for name in ids:
            yield case(12, f"{group}/{name}", "trial_v12", "OUT", name, compressed=True)
    for name, cfg in world_v13.scenarios():
        yield case(
            13,
            "trials/" + name,
            "studio_v13" if name.startswith("film") else "trial_v13",
            "OUT",
            name,
            compressed=True,
        )
    for script, items in [
        ("bench_v14", bench_v14.conditions()),
        ("trial_v14", world_v14.scenarios()),
        ("tagged_v14", tagged_v14.scenarios()),
    ]:
        for name, cfg in items:
            driver = (
                "compact_v14"
                if cfg["profile"] == "rover" and script != "bench_v14"
                else script
            )
            yield case(14, "trials/" + name, driver, "OUT", name, compressed=True)

    for variant in ("high", "missing"):
        for p in sorted((ROOT / "reports/v14/pilots" / variant).glob("*.json.gz")):
            key = p.name.removesuffix("-1.json.gz")
            yield case(
                14,
                variant + "/" + key,
                "trial_v14",
                "OUT",
                key,
                source=str(p.relative_to(ROOT)),
                compressed=True,
            )
    # Original full-camera configurations and the extra rest observations
    # have different launchers even though the nominal case names match.
    attempts = json.loads((ROOT / "reports/v14/audit.json").read_bytes())["attempts"]
    full = {
        r["name"]
        for r in attempts
        if not r.get("compact") and r["name"].startswith(("pair_rover_", "tag_rover_"))
    }
    for name in sorted(full):
        script = "tagged_v14" if name.startswith("tag_") else "trial_v14"
        yield case(14, "full/" + name, script, "OUT", name, compressed=True)
    for name in ("bench_vacuum_25_150", "bench_rover_50_125"):
        yield case(14, "extended/" + name, "settle_v14", "OUT", name, compressed=True)


if __name__ == "__main__":
    from collections import Counter

    p = list(plans())
    assert len(p) == len({a["key"] for a in p})
    print(len(p), Counter(a["version"] for a in p))
