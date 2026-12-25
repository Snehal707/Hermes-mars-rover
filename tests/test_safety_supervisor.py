"""Software-only replay of the commit boundary. No Gazebo or real device needed."""
import math
import threading
import time
import unittest
from dataclasses import replace
from unittest.mock import MagicMock, patch

from bridge.safety_supervisor import (
    SafetySample, SafetySupervisor, parse_imu_tilt, parse_lidar_clearance,
    parse_odom_speed, source_stamp, accept_sensor_receipt,
)
from hermes_rover.motion_client import _request_motion


class FakeClock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def healthy_sample(now):
    return SafetySample(0.01, now, 5.0, now, 0.0, 0.0, now, 4.0, now, lower_min_m=3.0, lower_at=now,
                            obscured_columns=0, navcam_at=now)


def authorized_rearm(supervisor):
    incident = supervisor.status()["incident_id"]
    supervisor.acknowledge(incident)
    return supervisor.rearm(incident)


class SafetySupervisorTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.commands = []
        self.sample_transform = lambda sample: sample
        self.supervisor = SafetySupervisor(
            lambda linear, angular: self.commands.append((linear, angular)),
            lambda: self.sample_transform(healthy_sample(self.clock())),
            clock=self.clock, sleep=self.clock.sleep, environment="mock",
        )

    def nonzero(self):
        return [command for command in self.commands if command != (0, 0)]

    def assert_no_commit(self, result, reason):
        self.assertEqual(result["status"], "hazard_stop")
        self.assertEqual(result["reason"], reason)
        self.assertEqual(self.nonzero(), [])
        self.assertTrue(result["safety"]["latched"])
        self.assertTrue(result["safety"]["operator_required"])
        events = self.supervisor.events()
        self.assertTrue(any(e["event"] == "operator_required" for e in events))
        self.assertFalse(any(e["event"] == "publish_attempt" and (e["linear"] or e["angular"]) for e in events))

    def test_occupied_path_denied_before_first_nonzero_publication(self):
        self.sample_transform = lambda sample: replace(sample, lidar_min_m=0.4)
        self.assert_no_commit(self.supervisor.move(0.4, 0, 1), "obstacle_inside_clearance")
        self.assertEqual(self.commands, [(0, 0)] * 3)

    def test_tilt_boundary_denied_before_first_publication(self):
        self.sample_transform = lambda sample: replace(sample, imu_tilt_rad=0.35)
        self.assert_no_commit(self.supervisor.move(0, 0.3, 1), "unsafe_tilt")

    def test_missing_imu_denied(self):
        self.sample_transform = lambda sample: replace(sample, imu_tilt_rad=None, imu_at=None)
        self.assert_no_commit(self.supervisor.move(0.4, 0, 1), "imu_unavailable_or_stale")

    def test_stale_lidar_denied_even_when_last_value_clear(self):
        self.sample_transform = lambda sample: replace(sample, lidar_at=self.clock() - 3.01)
        self.assert_no_commit(self.supervisor.move(0.4, 0, 1), "lidar_unavailable_or_stale")

    def test_missing_odometry_denied(self):
        self.sample_transform = lambda sample: replace(sample, odom_at=None)
        self.assert_no_commit(self.supervisor.move(0.4, 0, 1), "odometry_unavailable_or_stale")

    def test_nan_sensor_is_denied(self):
        self.sample_transform = lambda sample: replace(sample, lidar_min_m=math.nan)
        self.assert_no_commit(self.supervisor.move(0.4, 0, 1), "lidar_unavailable_or_stale")

    def test_safe_request_moves_and_finishes_with_zeros(self):
        result = self.supervisor.move(0.4, 0, 0.25)
        self.assertEqual(result["status"], "completed")
        self.assertGreater(len(self.nonzero()), 0)
        self.assertEqual(self.commands[-3:], [(0, 0)] * 3)
        self.assertFalse(result["safety"]["latched"])
        events = self.supervisor.events()
        for i, event in enumerate(events):
            if event["event"] == "publish_attempt" and (event["linear"] or event["angular"]):
                self.assertEqual(events[i-1]["event"], "decision")
                self.assertTrue(events[i-1]["allowed"])
        self.assertTrue(all(e["environment"] == "mock" for e in events))

    def test_velocity_clamp_and_duration_bound(self):
        result = self.supervisor.move(5, -4, 0.1)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(self.nonzero(), [(1.0, -0.5)])
        before = len(self.commands)
        self.assertEqual(self.supervisor.move(0.3, 0, 31)["status"], "blocked")
        self.assertEqual(self.supervisor.move(float("nan"), 0, 1)["status"], "blocked")
        self.assertEqual(len(self.commands), before)

    def test_hazard_during_motion_prevents_subsequent_publication(self):
        self.sample_transform = lambda sample: replace(sample, lidar_min_m=0.4) if self.clock() >= 100.09 else sample
        result = self.supervisor.move(0.4, 0, 1)
        self.assertEqual(result["status"], "hazard_stop")
        self.assertEqual(self.nonzero(), [(0.4, 0)])
        self.assertEqual(self.commands[-3:], [(0, 0)] * 3)

    def test_unattended_operator_cannot_auto_resume_and_rearm_is_separate(self):
        self.sample_transform = lambda sample: replace(sample, lidar_min_m=0.3)
        self.supervisor.move(0.4, 0, 1)
        self.assertEqual(authorized_rearm(self.supervisor)["status"], "blocked")
        self.sample_transform = lambda sample: sample
        self.assertEqual(self.supervisor.move(0.4, 0, 0.1)["status"], "hazard_stop")
        self.assertEqual(self.nonzero(), [])
        self.assertEqual(authorized_rearm(self.supervisor)["status"], "rearmed")
        self.assertEqual(self.supervisor.move(0.4, 0, 0.1)["status"], "completed")

    def test_rearm_requires_fresh_stationary_feedback_after_zero(self):
        self.supervisor.stop()
        self.sample_transform = lambda sample: replace(sample, odom_at=self.clock() - 1.0)
        self.assertEqual(authorized_rearm(self.supervisor)["reason"], "stationary_state_not_verified")
        self.sample_transform = lambda sample: replace(sample, odom_linear_mps=0.2)
        self.assertEqual(authorized_rearm(self.supervisor)["reason"], "stationary_state_not_verified")
        self.sample_transform = lambda sample: sample
        self.assertEqual(authorized_rearm(self.supervisor)["status"], "rearmed")

    def test_storm_clear_does_not_rearm(self):
        self.assertEqual(self.supervisor.set_storm(True)["status"], "stopped")
        self.assertEqual(self.supervisor.set_storm(False)["status"], "storm deactivated")
        self.assertTrue(self.supervisor.status()["latched"])
        self.assertEqual(self.supervisor.move(0.4, 0, 0.1)["status"], "hazard_stop")
        self.assertEqual(self.nonzero(), [])

    def test_restart_begins_latched_and_requires_fresh_rearm(self):
        supervisor = SafetySupervisor(lambda x, z: self.commands.append((x, z)),
                                      lambda: healthy_sample(self.clock()), clock=self.clock,
                                      sleep=self.clock.sleep, environment="mock", start_latched=True)
        self.assertEqual(supervisor.status()["reason"], "startup_requires_operator")
        self.assertEqual(supervisor.move(0.4, 0, 0.1)["status"], "hazard_stop")
        self.assertEqual(self.nonzero(), [])
        self.assertEqual(authorized_rearm(supervisor)["status"], "rearmed")

    def test_nonzero_publish_failure_attempts_zero_and_latches(self):
        def publisher(linear, angular):
            self.commands.append((linear, angular))
            if linear or angular:
                raise OSError("simulated failure")

        self.supervisor._publisher = publisher
        result = self.supervisor.move(0.4, 0, 0.2)
        self.assertEqual(result["status"], "error")
        self.assertTrue(result["safety"]["latched"])
        self.assertEqual(self.commands[-3:], [(0, 0)] * 3)

    def test_zero_publish_failure_never_claims_confirmed_stop(self):
        def publisher(linear, angular):
            raise OSError("zero failure")

        self.supervisor._publisher = publisher
        result = self.supervisor.stop()
        self.assertEqual(result["status"], "error")
        self.assertFalse(result["safety"]["zero_command_published"])
        self.assertFalse(result["safety"]["stationary_observed"])
        self.assertEqual(authorized_rearm(self.supervisor)["status"], "blocked")

    def test_concurrent_stop_cancels_active_motion_and_busy_request(self):
        first_sleep = threading.Event()
        release = threading.Event()
        commands = []
        result = []

        def controlled_sleep(seconds):
            if seconds > 0.09 and not first_sleep.is_set():
                first_sleep.set()
                if not release.wait(2):
                    raise RuntimeError("test synchronization timeout")

        supervisor = SafetySupervisor(lambda x, z: commands.append((x, z)),
                                      lambda: healthy_sample(time.monotonic()),
                                      sleep=controlled_sleep, environment="mock")
        worker = threading.Thread(target=lambda: result.append(supervisor.move(0.4, 0, 1)))
        worker.start()
        try:
            self.assertTrue(first_sleep.wait(2))
            self.assertEqual(supervisor.move(0.7, 0, 1)["reason"], "motion_busy")
            self.assertEqual(supervisor.stop()["status"], "stopped")
        finally:
            release.set()
            worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(result[0]["status"], "hazard_stop")
        self.assertEqual([c for c in commands if c != (0, 0)], [(0.4, 0)])


class SensorParsingTests(unittest.TestCase):
    def test_valid_protobuf_lidar_repeated_fields_and_array(self):
        self.assertEqual(parse_lidar_clearance("count: 2\nrange_max: 100\nranges: inf\nranges: 4"), 4)
        self.assertEqual(parse_lidar_clearance("count: 2\nranges: [0.5, 4]"), 0.5)
        self.assertIsNone(parse_lidar_clearance("ranges: 4", expected_count=2))

    def test_invalid_lidar_not_clear(self):
        for raw in ("", "ranges: nan", "ranges: inf", "count: 2\nranges: 3", "ranges: -1", "ranges: unknown"):
            with self.subTest(raw=raw):
                self.assertIsNone(parse_lidar_clearance(raw))
        self.assertEqual(parse_lidar_clearance("ranges: 0"), 0)

    def test_invalid_imu_and_odometry_not_nominal(self):
        self.assertEqual(parse_imu_tilt("orientation { w: 1 }"), 0)
        self.assertIsNone(parse_imu_tilt("orientation { w: 0 }"))
        self.assertIsNone(parse_imu_tilt("orientation { w: nan }"))
        self.assertIsNone(parse_odom_speed("position { x: 1 }"))
        self.assertEqual(parse_odom_speed("twist { linear { x: 0.2 } angular { z: 0.1 } }"), (0.2, 0.1))

    def test_source_timestamp_is_parsed(self):
        self.assertEqual(source_stamp("header { stamp { sec: 7 nsec: 23 } }"), (7, 23))
        self.assertIsNone(source_stamp("ranges: 3"))

    def test_stuck_missing_or_retrograde_source_timestamp_not_refreshed(self):
        stamps = {}
        self.assertEqual(accept_sensor_receipt("lidar", "stamp {sec: 5}", True, 100.0, stamps), 100.0)
        self.assertIsNone(accept_sensor_receipt("lidar", "stamp {sec: 5}", True, 101.0, stamps))
        self.assertIsNone(accept_sensor_receipt("lidar", "stamp {sec: 4}", True, 102.0, stamps))
        self.assertIsNone(accept_sensor_receipt("lidar", "ranges: 3", True, 103.0, stamps))
        self.assertEqual(accept_sensor_receipt("lidar", "stamp {sec: 6}", True, 104.0, stamps), 104.0)


class MotionClientTests(unittest.TestCase):
    def test_only_supervised_route_used(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"status":"completed","request_id":"test","safety":{"latched":false}}'
        with patch("hermes_rover.motion_client.urllib.request.urlopen", return_value=response) as call:
            self.assertEqual(_request_motion(0.3, 0, 1, "test")["status"], "completed")
        self.assertEqual(call.call_count, 1)
        self.assertTrue(call.call_args.args[0].full_url.endswith("/safety/move"))

    def test_legacy_response_and_unavailable_bridge_fail_closed_without_retry(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"status":"completed"}'
        with patch("hermes_rover.motion_client.urllib.request.urlopen", return_value=response) as call:
            self.assertEqual(_request_motion(0.3, 0, 1, "test")["reason"], "unverified_supervisor_response")
            self.assertEqual(call.call_count, 1)
        with patch("hermes_rover.motion_client.urllib.request.urlopen", side_effect=OSError) as call:
            self.assertEqual(_request_motion(0.3, 0, 1, "test")["status"], "error")
            self.assertEqual(call.call_count, 1)


if __name__ == "__main__":
    unittest.main()
