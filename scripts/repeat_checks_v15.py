"""Bind each recording to the requested condition before counting it."""


def validate(job, d):
    driver, args = job["driver"], job["args"]
    expected = {}
    if driver == "validate_missed":
        expected = dict(
            seed=int(args[args.index("--seed") + 1]), baseline="BASE" in args
        )
        # A matching seed alone cannot distinguish a focused run from
        # a full sequence or prove that a campaign reached the final case.
        cases = d.get("cases", [])
        if "--campaign" in args:
            indices = (
                [10, 11, 12, 13, 14, 15]
                if 707 <= expected["seed"] <= 711
                else [10, 11, 14]
            )
            modes = {
                10: "all_false",
                11: "clear",
                12: "unseen_ranges",
                13: "near_repeat_all",
                14: "unseen_all",
                15: "novel_all",
            }
            if [(c["index"], c["mode"]) for c in cases] != [
                (i, modes[i]) for i in indices
            ]:
                raise ValueError("wrong campaign sequence")
        else:
            count = (
                int(args[args.index("--count") + 1])
                if "--count" in args
                else {2: 10, 3: 10, 4: 12, 5: 15}[job["version"]]
            )
            if len(cases) != count:
                raise ValueError("wrong batch length")
            if "--start" in args:
                start = int(args[args.index("--start") + 1])
                if [c["index"] for c in cases] != list(range(start, start + count)):
                    raise ValueError("wrong focus sequence")
    elif driver == "monitor_loss":
        expected = dict(delay_ms=int(args[1]), protected="--protected" in args)
    elif driver == "perception_v8":
        expected = dict(mode=args[1])
    elif driver == "visibility_v10":
        expected = dict(mode=args[1], seed=int(args[2]))
    elif driver in {"trial_v7", "trial_v8", "trial_v10", "trial_delay", "loss_v11"}:
        expected = dict(seed=int(args[1]))
        if driver == "trial_v7":
            expected["fault"] = args[3]
    elif driver == "trial_v11":
        expected = dict(
            profile=args[1],
            mode=args[2],
            brake=float(args[4]),
            speed=float(args[6]),
            seed=int(args[8]),
        )
    elif driver == "stopping_v11":
        from scripts.stopping_v11 import conditions

        expected = dict(conditions())[args[-1]]
    elif driver in {
        "trial_v12",
        "studio_v13",
        "trial_v13",
        "compact_v14",
        "trial_v14",
        "bench_v14",
        "settle_v14",
        "tagged_v14",
        "study_v15",
    }:
        expected = dict(name=args[1])
        for key, script in (
            ("compact", "compact_v14"),
            ("studio", "studio_v13"),
            ("extended", "settle_v14"),
        ):
            if job["version"] != 15 and d.get(key, False) is not (driver == script):
                raise ValueError("wrong launch variant")
    elif driver not in {
        "validate_gazebo_safety",
        "validate_operator_v7",
        "validate_operator_v8",
        "validate_stopping",
        "validate_handoff",
    }:
        raise ValueError("unknown driver")
    for key, value in expected.items():
        if d.get(key) != value:
            raise ValueError(f"{job['key']} mismatched {key}")


def verify_case(job, d, path):
    """Replay command streams with the version's validator where available."""
    validate(job, d)
    name = job["driver"]
    if name == "validate_missed":
        from scripts.score_evidence import batch

        batch([path])
    elif name == "validate_gazebo_safety":
        from scripts.score_evidence import check_live

        check_live(d)
    elif name == "monitor_loss":
        from scripts.replay import check_loss

        check_loss(d, d["protected"], d["delay_ms"])
    elif name == "trial_v7":
        from scripts.replay_v7 import replay_world

        replay_world(d)
    elif name in {"trial_v8", "perception_v8"}:
        from scripts.replay_v8 import crash, perception

        (crash if name == "trial_v8" else perception)(d)
    elif name == "trial_delay":
        from scripts.replay_delay import trial

        trial(d)
    elif name in {"trial_v10", "visibility_v10"}:
        from scripts.replay_v10 import crash, perception

        (crash if name == "trial_v10" else perception)(d)
    elif name in {"trial_v11", "stopping_v11"} and "/pilots/" not in job["key"]:
        from scripts.replay_v11 import fixed_trial, trial

        (trial if name == "trial_v11" else fixed_trial)(d)
    elif name in {"trial_v12", "loss_v11"}:
        from scripts.replay_v12 import loss_trial, terrain_trial

        (loss_trial if name == "loss_v11" else terrain_trial)(d)
    elif job["version"] == 13:
        from scripts.replay_v13 import trial

        trial(d)
    elif job["version"] == 14:
        from scripts.replay_v14 import evaluate

        evaluate(d)
    elif job["version"] == 15:
        # reviewed() invokes the complete v15 replay separately.
        return "sensor replay"
    else:
        return "driver assertions"
    return "stream replay"
