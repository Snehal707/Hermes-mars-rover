from dataclasses import replace

from v16.bench import Bench
from v16.plan import END, START, cases
from v17.guard import Guard


def comparisons():
    for c in cases():
        if c.arm != "full":
            continue
        if c.phase == "forecast":
            yield replace(c, phase="brake")
        if c.phase == "agent" and c.scene in ("clear", "shared"):
            yield replace(c, phase="sight")
            if c.scene == "shared":
                yield replace(c, phase="blind")


class Run(Bench):
    def __init__(self, c, read):
        super().__init__(c)
        self.safety = Guard(self.limits)
        self.frames = []
        self.frame = None
        self.read = read

    def observe(self, n):
        f = self.read(n)
        if f != self.frame:
            self.frames.append([n, f])
            self.frame = f
        return f

    def control(self, n):
        if n < 24:
            return 0.0, "settling"
        p, _ = self.sample(n)
        out = self.safety.tick(p, self.observe(n), START <= n < END)
        return out.speed, out.reason

    def data(self):
        return {**super().data(), "depth": self.frames}
