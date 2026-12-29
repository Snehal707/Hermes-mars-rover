"""Replay the archive and the V15 studies. No simulator, network or actuation."""

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "reports/v15"


def main():
    for script in (
        "replay",
        "replay_v15",
        "availability_v15",
        "replay_crosscheck_v15",
        "replay_array_v15",
        "replay_cell_v15",
        "replay_probe_v15",
        "shortfall_v15",
        "pilots_v15",
        "statistics_v15",
        "retest_v15",
        "coverage_v15",
    ):
        cmd = [sys.executable, "-S", str(HERE / (script + ".py"))]
        if script not in ("replay", "pilots_v15", "retest_v15", "coverage_v15"):
            cmd.append("--check")
        if script == "statistics_v15":
            summary = json.loads(subprocess.check_output(cmd))
            versions = summary["versions"].values()
            full = sum(v["full"] for v in versions)
            total = sum(v["conditions"] for v in versions)
            print(
                f"Original campaign — {full}/{total} conditions, "
                f"{summary['recordings']} recordings from {summary['attempts']} attempts",
                flush=True,
            )
            for name, item in sorted(
                summary["monitor"].items(), key=lambda p: int(p[0][1:])
            ):
                print(
                    f"{name} monitor loss — {item['late_trials']}/{item['recordings']} with late output, "
                    f"p95 rest {item['rest_ms']['p95']} ms",
                    flush=True,
                )
        else:
            subprocess.run(cmd, check=True)
    print(
        "Repeat summary checked from compact records. For raw cross-version traces use the separate historical ZIP."
    )
    print(
        "Changed setups do not replace the original 18 shortfalls."
    )
    print("V15 simulation only. A replay match can include an unsafe start.")
    availability = json.loads((DATA / "availability.json").read_text())["summary"]
    for profile, row in availability.items():
        print(
            f"{profile}: {row['clear_outcomes']['completed']}/{row['attempts']} clear drives reported complete, {row['credited']} credited trials"
        )
    a = json.loads((DATA / "comparison.json").read_text())["attempts"]
    for name in sorted({r["name"] for r in a}):
        group = [r for r in a if r["name"] == name]
        done = [r for r in group if r["complete"]]
        print(
            f"{name}: {sum(r['starts'] for r in done)} starts in {len(done)} exposures, {len(group) - len(done)} attempts without credit"
        )


if __name__ == "__main__":
    main()
