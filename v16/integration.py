"""Separate rover follow-ups. Do not pool these runs with the fixed design."""

import argparse
import gzip
import json
import uuid
from dataclasses import replace
from pathlib import Path

from v16.bench import Bench, prompt, require, stationary
from v16.collect import digest, encode, source
from v16.fixture import ROOT, STEP, simulate, world
from v16.plan import Case, Scene, START, STEPS

FOLDER = ROOT / "reports/v16/integration"


def design():
    for i in range(3):
        for scene in ("handoff", "agent_exit", "invalid"):
            yield Case("integration", "rover", scene, 50000 + i, "full")


class Lane(Scene):
    def __init__(self, case):
        super().__init__(case)
        # Inject the point omission, not a change to either safety threshold.
        self.name = "omitted" if case.scene == "handoff" else "clear"

    def pose(self, n):
        if self.name == "clear":
            return self.start, self.offset
        # Already inside the omitted point range (1.5 m) while approaching.
        approach = min(1, max(0, (n - 96 - self.shift) / 100))
        retreat = min(1, max(0, (n - 205) / 60))
        return 1.46 - 0.4 * approach + 0.8 * retreat, self.offset


class Sequence(Bench):
    def __init__(self, case, ask, terminate):
        super().__init__(case, ask)
        self.scene = Lane(case)
        self.terminate = terminate
        self.request = False
        self.calls = []
        self.exit_code = None

    def control(self, n):
        if n < 24:
            return 0.0, "settling"
        p, _ = self.sample(n)
        scene = self.case.scene
        if scene == "agent_exit" and n == 120:
            self.exit_code = self.terminate()
            require(self.exit_code == -9, "worker did not terminate")
        if self.exit_code is not None:
            p = replace(p, heartbeat=119 * STEP)
        if scene == "handoff":
            if n == 220:
                self.actions.append([n, "ack", self.guard.acknowledge(operator=True)])
            if n in (226, 290):
                # Trusted simulator operator. Require two independent clear reports
                # and a recent stationary window. Never replay the old request.
                ok = self.guard.rearm(
                    p,
                    operator=n == 290,
                    rest_confirmed=all(map(stationary, self.rows[-10:])),
                    scene_verified=p.primary_clear and p.track.x >= 1.5,
                )
                self.actions.append([n, "rearm", ok])
                if ok:
                    self.request = False
                    return 0.0, "rearmed"
        if n == START or (scene == "handoff" and n in (214, 300)):
            msg = prompt(self.case.profile, scene, self.bin)
            answer = self.ask(msg)
            require(answer["message"] == msg, "wrong prompt")
            self.calls.append([n, answer])
            self.request = answer["choice"] == "DRIVE"
            if scene == "invalid":
                # Corrupt the proposal in the interface AFTER real inference.
                self.request = "DRIVE 99"
        permit = self.guard.tick(p, self.request if n < 375 else False)
        return permit.speed, permit.reason

    def data(self):
        return {**super().data(), "calls": self.calls, "exit_code": self.exit_code}


def provenance(c, nonce):
    return dict(
        nonce=nonce,
        world=digest(world(c.profile, nonce)),
        source=source(),
        integration=digest(Path(__file__).read_bytes()),
    )


def collect(folder):
    from v16.planner import Planner

    folder.mkdir(parents=True, exist_ok=True)
    for c in design():
        path = folder / (c.key + ".json.gz")
        if path.exists():
            raise FileExistsError(path)
        nonce = uuid.uuid4().hex
        info = provenance(c, nonce)
        with path.with_suffix(".started").open("xb") as f:
            f.write(encode(info))
        agent = Planner()

        def terminate():
            require(agent.p.poll() is None, "worker already stopped")
            agent.p.kill()
            return agent.p.wait(timeout=5)

        b = Sequence(c, agent, terminate)
        try:
            simulate(c.profile, nonce, STEPS, b.before, b.after)
        except Exception:
            path.with_suffix(".incomplete").write_bytes(encode(b.data()))
            raise
        finally:
            agent.close()
        with path.open("xb") as f:
            f.write(gzip.compress(encode({**info, **b.data()}), mtime=0))
        path.with_suffix(".started").unlink()
        print(
            c.key, b.decisions, b.actions, [a["choice"] for _, a in b.calls], flush=True
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    collect(parser.parse_args().folder)
