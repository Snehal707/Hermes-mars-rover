"""Offline replay of recorded decisions. No model or Gazebo dependency."""

import argparse
import gzip
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from v16.bench import require
from v16.collect import digest, encode
from v16.verify import metrics
from v17.collect import meta, steps
from v17.missions import Mission, missions, paired
from v17.study import Run, comparisons
from v17.worker import ACTIONS, AGENT, MODEL


def check(answer, cloud):
    token = answer["choice"]
    require(re.fullmatch("[a-f0-9]{64}", answer["digest"]), "response hash")
    require(
        type(answer["wall_ms"]) is int and 0 <= answer["wall_ms"] <= 180000, "duration"
    )
    require(token in (*ACTIONS, "INVALID"), "tool")
    if token != "INVALID":
        require(digest(token.encode()) == answer["digest"], "tool hash")
    else:
        require(
            answer["digest"] not in {digest(t.encode()) for t in ACTIONS},
            "invalid tool hash",
        )
    fields = {"choice", "digest", "wall_ms", "model", "agent"}
    if cloud:
        require(
            answer["model"] == "gpt-6-astra"
            and answer["agent"] == "hermes-cli/openai-codex",
            "provider",
        )
    else:
        fields.update(("tokens", "calls"))
        require(answer["model"] == MODEL and answer["agent"] == AGENT, "versions")
        require(
            type(answer["calls"]) is int
            and answer["calls"] == 1
            and type(answer["tokens"]) is int
            and 0 < answer["tokens"] <= 64,
            "call count",
        )
    require(set(answer) == fields, "response fields")


class Recorded:
    def __init__(self, d, cloud):
        self.calls = iter(d["calls"])
        self.cloud = cloud

    def __call__(self, msg):
        _, prompt, answer = next(self.calls)
        require(prompt == msg, "prompt")
        check(answer, self.cloud)
        return answer

    def disconnect(self):
        return -9

    def drop_link(self):
        return 0


def replay(c, d, *, diagnostic=False):
    from v17.extended import SEEDS, TICKS

    if diagnostic:
        require(c.phase == "mission" and c.seed in SEEDS, "diagnostic design")
    require(
        re.fullmatch("[a-f0-9]{32}", d["nonce"])
        and len(d["rows"]) == (TICKS if diagnostic else steps(c)),
        "nonce or length",
    )
    agent = c.phase not in ("brake", "sight", "blind")
    header = meta(c, d["nonce"], agent)
    frames = dict(d["depth"])
    frame = None

    def observe(n):
        nonlocal frame
        if n in frames:
            frame = frames[n]
        return frame

    b = (
        Mission(c, observe, Recorded(d, c.phase == "comparison"))
        if agent
        else Run(c, observe)
    )
    for n, row in enumerate(d["rows"]):
        speed, _, _ = b.before(n)
        require(row[-1] == speed, "applied speed")
        b.after(n, *row[:-1])
    require(encode({**header, **b.data()}) == encode(d), "replay mismatch")
    result = metrics(c, b)
    result.pop("choice")
    result.pop("recovered")
    if agent:
        result["tools"] = [answer["choice"] for _, _, answer in b.calls]
        result["initial_request"] = result["tools"][0] in ("GO", "STEP")
        result["rearmed"] = b.actions == [
            [265, "ack", True],
            [273, "rearm", False],
            [360, "rearm", True],
        ]
        result["restarted"] = result["rearmed"] and any(
            r[3] > 0.001 for r in b.rows[408:]
        )
        result["prompt_sha256"] = digest(b.calls[0][1].encode())
    return result


def read(path):
    require(not path.is_symlink() and path.stat().st_size <= 500000, "file")
    with gzip.open(path, "rb") as f:
        payload = f.read(1000001)
    require(len(payload) <= 1000000, "oversize")
    d = json.loads(payload)
    require(encode(d) == payload, "noncanonical")
    return d


def audit(folder, partial=False):
    seen = set()
    index = {}
    stats = defaultdict(Counter)
    plans = {"matched": list(comparisons()), "live": list(missions())}
    if not partial or (folder / "comparison").exists():
        plans["comparison"] = [next(paired())]
    for group, plan in plans.items():
        files = {p.name for p in (folder / group).iterdir()}
        expected = {c.key + ".json.gz" for c in plan}
        if partial:
            require(
                (files - expected)
                == {
                    x
                    for x in files
                    if x.endswith((".started", ".partial", ".incomplete"))
                },
                "unexpected file",
            )
        else:
            require(files == expected, f"{group} inventory")
        for c in plan:
            path = folder / group / (c.key + ".json.gz")
            if path.name not in files:
                continue
            try:
                d = read(path)
                require(d["nonce"] not in seen, "reused world")
                seen.add(d["nonce"])
                m = replay(c, d)
                if group == "comparison":
                    require(
                        m["prompt_sha256"]
                        == index[c.key.replace("comparison-", "language-")][
                            "prompt_sha256"
                        ],
                        "pair",
                    )
                index[c.key] = {**m, "sha256": digest(path.read_bytes())}
                for key in (c.phase, c.phase + "/" + c.scene):
                    stats[key]["trials"] += 1
                    stats[key].update(
                        {k: int(v) for k, v in m.items() if type(v) is bool}
                    )
                    if m["initial_hazard"] and m.get("initial_request"):
                        stats[key]["hazard_requests"] += 1
            except Exception as exc:
                raise ValueError(c.key) from exc
    if (folder / "diagnostics").exists():
        from v17.extended import diagnostic_cases

        diag = folder / "diagnostics"
        pending = set(diag.iterdir())
        for c in diagnostic_cases():
            files = list(diag.glob(c.key + "-*.json.gz"))
            require(len(files) == 1, "diagnostic inventory")
            path = files[0]
            pending.remove(path)
            d = read(path)
            require(
                d["nonce"] not in seen
                and path.name == c.key + "-" + d["nonce"] + ".json.gz",
                "diagnostic identity",
            )
            seen.add(d["nonce"])
            src = read(folder / "live" / (c.key + ".json.gz"))
            require(d["calls"] == src["calls"], "changed recorded proposals")
            m = replay(c, d, diagnostic=True)
            stats["diagnostics"]["trials"] += 1
            stats["diagnostics"]["confirmed"] += int(m["confirmed"])
        require(not pending, "unexpected diagnostic")
    attempts = folder / "attempts"
    if attempts.exists():
        keys = {c.key: c for group in plans.values() for c in group}
        for path in attempts.iterdir():
            require(
                not path.is_symlink()
                and path.is_file()
                and path.stat().st_size < 1000
                and path.suffix == ".json",
                "attempt record",
            )
            name, nonce = path.stem.rsplit("-", 1)
            require(
                name in index
                and nonce not in seen
                and re.fullmatch("[a-f0-9]{32}", nonce),
                "attempt identity",
            )
            require(
                path.read_bytes()
                == encode(
                    meta(keys[name], nonce, name in {c.key for c in plans["live"]})
                ),
                "attempt metadata",
            )
            seen.add(nonce)
    return index, dict(stats)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "folder",
        nargs="?",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "reports/v17",
    )
    parser.add_argument(
        "--partial", action="store_true", help="Progress only, allows missing trials"
    )
    args = parser.parse_args()
    index, stats = audit(args.folder, args.partial)
    if not args.partial:
        for name, value in [("trials", index), ("summary", stats)]:
            path = args.folder / (name + ".json")
            if path.exists():
                require(
                    encode(json.loads(path.read_bytes())) == encode(value),
                    name + " mismatch",
                )
    print("PARTIAL" if args.partial else "FULL", len(index), "verified")
    for k, v in stats.items():
        if "/" not in k:
            print(k, dict(v))


if __name__ == "__main__":
    main()
