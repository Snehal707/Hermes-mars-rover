import threading
from types import SimpleNamespace

import pytest

from bridge.drive_watchdog import DriveWatchdog, Lease
from bridge.guard_v7 import LEASE, MAX_SPEED
from scripts.replay import ROOT, check_loss, read


def command(speed=0., yaw=0.):
    return SimpleNamespace(linear=SimpleNamespace(x=speed, y=0., z=0.),
                           angular=SimpleNamespace(x=0., y=0., z=yaw))


def test_zero_required_and_no_restart_after_unexpected_motion():
    state = Lease()
    assert state.accept(0, command(.1)) == 0
    assert state.tripped
    assert state.accept(.01, command()) == 0
    assert state.accept(.02, command(.1)) == 0


def test_renewal_and_graceful_stop_allow_another_command():
    state = Lease()
    assert state.accept(0, command()) == 0
    assert state.accept(1, command(MAX_SPEED)) == MAX_SPEED
    assert state.accept(1.1, command(.1)) == .1
    assert not state.check(1.2)
    assert state.accept(1.21, command()) == 0
    assert state.accept(5, command(.12)) == .12


@pytest.mark.parametrize("speed", [0., .1])
def test_expired_even_when_late_message_precedes_next_simulation_tick(speed):
    state = Lease()
    state.accept(0, command())
    state.accept(1, command(.1))
    assert state.accept(1 + LEASE, command(speed)) == 0
    assert state.tripped
    assert state.accept(2, command(.1)) == 0


@pytest.mark.parametrize("msg", [command(-.1), command(.16), command(float("nan")),
                                 command(float("inf")), command(0., .01)])
def test_out_of_profile_input_trips(msg):
    state = Lease()
    state.accept(0, command())
    assert state.accept(1, msg) == 0
    assert state.tripped


def test_server_ticks_repeat_zero_on_expiry(monkeypatch):
    system = DriveWatchdog()
    commands = []
    publisher = SimpleNamespace(publish=lambda m: commands.append(m.linear.x) or True)
    system.output = publisher
    system.message = command
    system.lock = threading.Lock()
    system.lease = Lease()
    system.next_zero = 0.
    times = iter([0., 1., 1.14, 1.15, 1.16, 1.22, 1.23])
    monkeypatch.setattr("bridge.drive_watchdog.time", SimpleNamespace(monotonic=lambda: next(times)))
    system.receive(command())
    system.receive(command(.1))
    for _ in range(4):
        system.pre_update(None, None)
    system.receive(command(.1))
    assert commands == [0., .1, 0., 0., 0.]


@pytest.mark.parametrize("change", ["missing_zero", "resume", "still_moving", "no_kill",
                                     "unauthorized", "short_window", "no_control"])
def test_monitor_loss_replay_rejects_corruption(change):
    data = read(ROOT / "reports/v7/loss/leased-0.json")
    assert check_loss(data, True, 0)["rest_ms"] > 0
    if change == "missing_zero":
        data["output"] = [row for row in data["output"] if row[0] < data["kill"]]
    elif change == "resume":
        data["output"][-1][1] = .12
    elif change == "still_moving":
        data["odom"][-1][2] = .12
    elif change == "no_kill":
        data["exitcode"] = 0
    elif change == "unauthorized":
        next(e for e in data["events"] if e["event"] == "acknowledged")["incident_id"] = ""
    elif change == "short_window":
        data["odom"] = data["odom"][:-3]
    elif change == "no_control":
        data["control"] = "blocked"
    with pytest.raises(ValueError):
        check_loss(data, True, 0)
