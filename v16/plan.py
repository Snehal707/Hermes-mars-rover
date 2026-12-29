"""Fixed matched design. A seed changes the world, never the policy."""

from dataclasses import dataclass
from random import Random

from v16.fixture import BODIES, STEP

START = 80
END = 330
STEPS = 430
DESIGN = {
    "portable": (
        "clear near stale loss invalid monitor emergency stop primary_fault dropout",
        5,
        ["full"],
    ),
    "sensing": (
        "clear near internal omitted remembered secondary_miss shared shared_late dropout far_side",
        5,
        ["point", "memory", "secondary", "full"],
    ),
    "forecast": (
        "steady approach fast accelerate reduced delayed crossing late_entry receding stationary",
        10,
        ["reactive", "full"],
    ),
    "agent": (
        "clear near omitted remembered shared urgent stop monitor surprise stale",
        10,
        ["full"],
    ),
}


@dataclass(frozen=True)
class Case:
    phase: str
    profile: str
    scene: str
    seed: int
    arm: str

    @property
    def key(self):
        return f"{self.phase}-{self.profile}-{self.scene}-{self.seed}-{self.arm}"


def cases():
    for idx, (phase, (scenes, reps, arms)) in enumerate(DESIGN.items(), 1):
        for j, profile in enumerate(list(BODIES)[: 3 if idx == 1 else 2]):
            for k, scene in enumerate(scenes.split()):
                for r in range(reps):
                    for arm in arms:
                        yield Case(
                            phase,
                            profile,
                            scene,
                            idx * 10000 + j * 1000 + k * 10 + r,
                            arm,
                        )


class Scene:
    def __init__(self, case):
        r = Random(case.seed)
        self.name = case.scene
        self.width = BODIES[case.profile][1]
        self.brake = 0.125 if case.scene == "reduced" else 0.25
        self.lag = 26 if case.scene == "delayed" else r.randrange(4, 11)
        self.shift = r.randrange(-6, 7)
        self.bias = r.uniform(-0.002, 0.002)
        self.start = r.uniform(1.78, 1.92)
        self.end = r.uniform(1.011, 1.023)
        self.near = r.uniform(0.70, 0.97)
        self.offset = r.uniform(-0.1, 0.1)

    def pose(self, n):
        scene = self.name
        if scene in (
            "near",
            "internal",
            "omitted",
            "remembered",
            "shared",
            "urgent",
            "secondary_miss",
            "shared_late",
            "primary_fault",
        ):
            return self.near, self.offset
        if scene == "far_side":
            return self.near, self.width + 0.45
        t = (n - 110 - self.shift) * STEP
        if scene in ("approach", "fast", "accelerate", "delayed", "reduced"):
            duration = {"fast": 0.35, "approach": 0.85}.get(scene, 0.62)
            progress = min(1, max(0, t / duration))
            if scene == "accelerate":
                progress **= 2
            return self.start - (self.start - self.end) * progress, self.offset
        if scene == "crossing":
            return self.end, self.width + max(0, 0.8 - 1.15 * max(t, 0))
        if scene in ("late_entry", "surprise") and t >= 0.34:
            return self.near, self.offset
        if scene == "receding":
            return 1.27 + max(0, t) * 0.4, self.offset
        if scene == "stationary":
            return 1.24 + self.bias, self.offset
        return self.start, self.offset
