"""Unit checks for the experimental simulation interlock. No Gazebo bindings."""
from types import SimpleNamespace as Struct
import threading
import unittest
from unittest.mock import patch

from bridge.guard_v7 import LEASE, MAX_AGE
from bridge.interlock_v10 import Reading, ServerInterlock, SingleStart, decode


def twist(speed, yaw=0.):
    return Struct(linear=Struct(x=speed, y=0., z=0.), angular=Struct(x=0., y=0., z=yaw))


def camera(sec=1, nsec=0, pose=True, models=()):
    return Struct(header=Struct(stamp=Struct(sec=sec, nsec=nsec)), model=models,
                  HasField=lambda field: pose and field == "pose")


class TestOccupancy(unittest.TestCase):
    def test_empty_and_occupied(self):
        clear = decode(camera(), Reading(), 1.)
        self.assertIsNone(clear.risk(1. + MAX_AGE))
        self.assertEqual(clear.risk(1. + MAX_AGE + .0001), "occupancy_stale")
        self.assertEqual(clear.risk(.9), "occupancy_stale")
        detection = decode(camera(2, models=[object()]), clear, 2.)
        self.assertEqual(detection.risk(2.), "zone_occupied")

    def test_missing_and_replayed_are_denied(self):
        previous = decode(camera(), Reading(), 1.)
        for msg in (None, camera(), camera(0), camera(2, -1), camera(2, 10**9), camera(2, pose=False)):
            invalid = decode(msg, previous, 2.)
            self.assertEqual(invalid.risk(2.), "occupancy_missing")
            self.assertEqual(invalid.stamp, previous.stamp)
            self.assertEqual(decode(camera(), invalid, 3.).risk(3.), "occupancy_missing")


class TestSingleStart(unittest.TestCase):
    def setUp(self):
        self.gate = SingleStart()
        self.assertEqual(self.gate.command(0., twist(0.), True, "occupancy_missing"), 0.)

    def test_no_startup_zero(self):
        self.assertEqual(SingleStart().command(0., twist(.1), True, None), 0.)

    def test_renew_then_stop_and_start_new_request(self):
        self.assertEqual(self.gate.command(.1, twist(.12), True, None), .12)
        for now in (.2, .3, .4, .5):
            self.assertIsNone(self.gate.command(now, twist(.12), True, None))
            self.assertEqual(self.gate.deadline, now+LEASE)
        self.assertEqual(self.gate.command(.6, twist(0.), True, None), 0.)
        self.assertEqual(self.gate.command(2., twist(.08), True, None), .08)

    def test_renewal_exactly_at_expiry_fails(self):
        self.gate.command(1., twist(.12), True, None)
        self.assertEqual(self.gate.command(1.+LEASE, twist(.12), True, None), 0.)
        self.assertTrue(self.gate.tripped)

    def test_no_restart_after_fault(self):
        for msg, alive, risk in ((twist(.12), False, None), (twist(.12), True, "zone_occupied"),
                                 (twist(.10), True, None), (twist(-.1), True, None),
                                 (twist(.12, .01), True, None), (twist(float("nan")), True, None)):
            gate = SingleStart()
            gate.command(0., twist(0.), True, None)
            gate.command(.1, twist(.12), True, None)
            self.assertEqual(gate.command(.2, msg, alive, risk), 0.)
            self.assertTrue(gate.tripped)
            gate.command(.3, twist(0.), True, None)
            self.assertEqual(gate.command(.4, twist(.12), True, None), 0.)

    def test_stale_and_missing_block_first_start(self):
        for risk in ("occupancy_stale", "occupancy_missing", "zone_occupied"):
            gate = SingleStart()
            gate.command(0., twist(0.), True, None)
            self.assertEqual(gate.command(.1, twist(.12), True, risk), 0.)
            self.assertTrue(gate.tripped)

    def test_server_does_not_wait_for_renewal(self):
        for failure in ("exit", "occupancy", "silence", "expiry"):
            server = ServerInterlock()
            server.active = True
            server.lock = threading.Lock()
            server.next_zero = 0.
            server.lease = SingleStart()
            sent = []
            server.send = sent.append
            server.poll = Struct(poll=lambda _: [])
            server.zone = Struct(read=lambda: Reading(1, 1., False))
            with patch("bridge.interlock_v10.time.monotonic", return_value=1.) as now:
                server.receive(twist(0.))
                server.receive(twist(.12))
                if failure == "exit":
                    server.poll.poll = lambda _: [(11, 1)]
                elif failure == "occupancy":
                    server.check_zone(Reading(2, 1., True))
                elif failure == "silence":
                    server.zone.read = lambda: Reading(1, .5, False)
                now.return_value = 1. + (LEASE if failure == "expiry" else .01)
                server.pre_update(None, None)
                now.return_value += .06
                server.pre_update(None, None)
                self.assertEqual(sent, [0., .12, 0., 0.])
