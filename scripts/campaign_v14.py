"""One process and private partition per world. Explicit retries only."""

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.bench_v14 import conditions


def run(folder, group, only, compact=False):
    plans = dict(conditions())
    if group != "bench":
        from scripts.world_v14 import scenarios

        plans.update(scenarios())
        if group == "tag":
            from scripts.tagged_v14 import scenarios as tags

            plans.update(tags())
    chosen = only or [n for n in plans if n.startswith(group + "_")]
    if not chosen or any(
        n not in plans or not n.startswith(group + "_") for n in chosen
    ):
        raise ValueError("unknown condition or group")
    folder.mkdir(exist_ok=True, parents=True)
    failures = []
    for name in dict.fromkeys(chosen):
        previous = list(folder.glob(name + "-*.json.gz"))
        if previous and not only:
            continue
        out = folder / f"{name}-{len(previous) + 1}.json.gz"
        print(out.name, flush=True)
        driver = {"bench": "bench_v14.py", "tag": "tagged_v14.py"}.get(
            group, "trial_v14.py"
        )
        if plans[name]["profile"] == "rover" and (
            group in ("motion", "fault") or (compact and group in ("pair", "tag"))
        ):
            driver = "compact_v14.py"
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / driver), str(out.resolve()), name],
            cwd=ROOT,
            check=False,
        )
        if result.returncode:
            failures.append(name)
    if failures:
        raise SystemExit(f"Inspect retained attempts: {failures}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "group", choices=["bench", "pair", "home", "motion", "fault", "tag"]
    )
    parser.add_argument("--only", nargs="+")
    parser.add_argument(
        "--compact",
        action="store_true",
        help="Also omit unused cameras on rover pair/tag follow-ups",
    )
    args = parser.parse_args()
    run(args.folder, args.group, args.only, args.compact)
