"""Describe repeated startup and rearm failures. Never award motion-test credit."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from repeat_v15 import ROOT, checked_path, digest, plans, read, source_tree


def signature(job, d):
    """Match the recorded symptom only. A timeout alone is inconclusive."""
    if d.get("complete", d.get("passed")) is not False:
        return None
    events = d.get("events", [])
    published = [e for e in events if e["event"] == "publish_ok"]
    if not published or any(e["linear"] != 0 or e["angular"] != 0 for e in published):
        return None
    if job["key"] == "v2/live1":
        decisions = [
            i
            for i, e in enumerate(events)
            if e["event"] == "decision"
            and e.get("reason") == "imu_unavailable_or_stale"
        ]
        denied = [
            i
            for i, e in enumerate(events)
            if e["event"] == "rearm_denied"
            and e.get("reason") == "depth_unavailable_or_stale"
        ]
        if (
            d.get("checks")
            and d["checks"][-1]["check"] == "imu_disconnected"
            and decisions
            and denied
            and decisions[-1] < denied[-1]
        ):
            return "imu_test_depth_rearm_denial"
    elif job["key"].startswith("v14/missing/"):
        samples = d.get("samples", [])
        if (
            d.get("name") == job["args"][1]
            and d.get("category") == "timeout:"
            and d.get("failure") == "RuntimeError"
            and d.get("cases") == []
            and d.get("arms") == []
            and d.get("placements") == []
            and len(samples) >= 2
            and samples[-1]["sim"] > samples[0]["sim"]
            and all(
                r["seq"] == n
                and r["phase"] == "idle"
                and not r["request"]
                and r["risk"] == "geometry_unavailable"
                and r["failure"]
                for n, r in enumerate(samples, 1)
            )
            and all(
                d.get(key) and all(x == 0 and z == 0 for _, x, z in d[key])
                for key in ("output", "monitor")
            )
        ):
            return "geometry_unavailable_before_request"
    return None


def inspect(home):
    jobs = {
        j["key"]: j
        for j in plans()
        if j["key"] == "v2/live1" or j["key"].startswith("v14/missing/")
    }
    summary = {k: Counter() for k in jobs}
    seen = set()
    for line in (home / "attempts.jsonl").read_text().splitlines():
        row = json.loads(line)
        k = row["key"]
        if k not in jobs:
            continue
        job = jobs[k]
        if row["recorded"] or not row.get("trace") or not row.get("sources"):
            summary[k]["outside_diagnostic"] += 1
            continue
        path = checked_path(home, f"runs/{k}/{row['number']}/{row['trace']}")
        if digest(path) != row["sha256"]:
            raise ValueError("trace changed")
        d = read(path)
        fingerprint = hashlib.sha256(json.dumps(d, sort_keys=True).encode()).digest()
        if fingerprint in seen:
            raise ValueError("duplicate recording")
        seen.add(fingerprint)
        original = read(ROOT / job["source"])
        root = source_tree(job, home)
        if (
            not d.get("sha256")
            or d["sha256"] != original["sha256"]
            or any(
                digest(checked_path(root, name)) != sha
                for name, sha in d["sha256"].items()
            )
        ):
            raise ValueError("source mismatch")
        label = signature(job, d)
        if label and label == signature(job, original):
            summary[k][label] += 1
        else:
            summary[k]["other_or_inconclusive"] += 1
    return {"motion_credits_awarded": 0, "attempts_by_symptom": summary}


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("campaign", type=Path)
    print(json.dumps(inspect(cli.parse_args().campaign.resolve()), indent=2))
