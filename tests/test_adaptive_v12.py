"""Camera, policy, fail-closed transport, and generated world regression checks."""

from dataclasses import asdict, replace
import math
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import pytest

from bridge.adaptive_v12 import envelope, check, EARLIEST_GAP
from bridge.geometry_v11 import required
from bridge.perception_v12 import Cloud, decode, project, projection, HEIGHT, WIDTH, FRAME, MOUNTS, UNPACK
from bridge.server_v12 import TracedLease
from scripts.world_v12 import scenarios, world, config


def fresh():
    return Cloud(1_000_000_000, 1.0, "f" * 64, 1.0, (None,) * 9)


def projected(profile):
    _, v, _ = projection(profile)
    height = MOUNTS[profile][2]
    return [
        height / -v[r] if v[r] < -height / 10 else math.inf for r in range(HEIGHT) for _ in range(WIDTH)
    ]


@pytest.mark.parametrize("profile", MOUNTS)
def test_depth_body_frame(profile):
    values = projected(profile)
    result = project(UNPACK.pack(*values), profile, 10, 1.0)
    assert result.floor == 1.0 and result.gap is None
    values[(HEIGHT // 2) * WIDTH + WIDTH // 2] = 0.775
    obstacle = project(UNPACK.pack(*values), profile, 10, 1.0)
    assert obstacle.gap == pytest.approx(0.775 - MOUNTS[profile][-1])
    assert obstacle.strips[4] == obstacle.gap
    assert envelope(obstacle, 1.0, 0.01, 0.0, 0.25)["fault"] == "depth_corridor"


@pytest.mark.parametrize("bad", [-math.inf, math.nan, 0.0, -0.5, 0.001, 11.0])
def test_bad_pixel_invalidates_image(bad):
    raw = projected("rover")
    raw[0] = bad
    with pytest.raises(ValueError):
        project(UNPACK.pack(*raw), "rover", 1, 1.0)


def test_blind_is_not_clear():
    r = project(UNPACK.pack(*([math.inf] * WIDTH * HEIGHT)), "rover", 1, 1.0)
    assert r.gap is None and r.fault(1.0, 0.01) == "cloud_invalid"


def frame():
    item = SimpleNamespace
    fmt = item(enum_type=item(values_by_number={13: item(name="R_FLOAT32")}))
    return item(
        header=item(stamp=item(sec=1, nsec=0), data=[item(key="frame_id", value=[FRAME])]),
        width=WIDTH,
        height=HEIGHT,
        step=WIDTH * 4,
        pixel_format_type=13,
        DESCRIPTOR=item(fields_by_name={"pixel_format_type": fmt}),
        data=UNPACK.pack(*projected("rover")),
    )


def test_replayed_or_wrong_frame():
    msg = frame()
    valid = decode(msg, "rover", 0, 1.0)
    assert valid.gap is None
    with pytest.raises(ValueError):
        decode(msg, "rover", valid.stamp, 1.01)
    msg.header.data[0].value = ["other"]
    with pytest.raises(ValueError):
        decode(msg, "rover", 0, 1.0)
    msg = frame()
    msg.header.stamp.nsec = 10**9
    with pytest.raises(ValueError):
        decode(msg, "rover", 0, 1.0)


@pytest.mark.parametrize(
    "change",
    [
        dict(stamp=0),
        dict(stamp=-1),
        dict(stamp=10**10),
        dict(received=1.5),
        dict(received=0),
        dict(received=math.nan),
        dict(floor=0.699),
        dict(floor=math.inf),
        dict(floor=True),
        dict(digest="x"),
        dict(strips=[None] * 10),
        dict(strips=[math.nan] * 9),
        dict(strips=[False] * 9),
        dict(strips=[-0.1] * 9),
    ],
)
def test_faults_cannot_earn_a_speed(change):
    blocked = envelope(replace(fresh(), **change), 1.0, 1.0, 0.01, 0.25)
    assert blocked["fault"] and blocked["cap"] == 0


@pytest.mark.parametrize("speed", [-0.001, math.nan, math.inf, 0.151, True])
def test_invalid_speed(speed):
    assert envelope(fresh(), 1.0, 1.0, speed, 0.25)["fault"] == "invalid_envelope"


@pytest.mark.parametrize("quality,age,cap", [(1.0, 0.0, 0.031), (0.94, 0.0, 0.020), (1.0, 0.15, 0.020)])
def test_reserve_sweep(quality, age, cap):
    frame = replace(fresh(), floor=quality)
    for mm in range(151):
        speed = mm / 1000
        result = envelope(frame, 1.0, 1.0 + age, speed, 0.5)
        assert result["limit"] >= required(speed, 0.5)
        assert result["cap"] == cap
        assert bool(result["fault"]) == (speed > cap)
        if not result["fault"]:
            assert result["limit"] < EARLIEST_GAP


def test_at_or_inside_floor_stays_locked():
    for gap in (0.0, 0.999, 1.0, 1.01):
        frame = replace(fresh(), strips=(gap,) + (None,) * 8)
        assert envelope(frame, 1.0, 1.0, 0.0, 0.25)["fault"] == "depth_corridor"


def test_checks_independent_geometry_and_clock():
    row = dict(
        at=1.0,
        sim=1.0,
        cloud=asdict(fresh()),
        gap=None,
        target=0.0,
        vx=0.0,
        vy=0.0,
        wheels=[0.0, 0.0],
        adaptive_fault=None,
    )
    assert check(row, 1.0, 0.025, 0.25) is None
    assert check(row, 1.0, 0.15, 0.25) == "speed_reserve"
    assert check(dict(row, gap=0.8), 1.0, 0.025, 0.25) == "braking_boundary"
    assert check(dict(row, cloud=None), 1.0, 0.025, 0.25) == "cloud_missing"
    assert check(dict(row, wheels=[0.08, 0.08]), 1.0, 0.0, 0.25) == "speed_reserve"
    assert check(row, 1.16, 0.025, 0.25)
    assert check(dict(row, sim=1.21), 1.0, 0.025, 0.25) == "cloud_stale"
    assert check(dict(row, cloud={}), 1.0, 0.025, 0.25) == "adaptive_invalid"


@pytest.mark.parametrize("cause", ["monitor_exit", "occupancy_stale", "lease_expired"])
def test_lease_retains_first_trip(cause):
    def msg(v):
        def axis(x):
            return SimpleNamespace(x=x, y=0.0, z=0.0)

        return SimpleNamespace(linear=axis(v), angular=axis(0.0))

    lease = TracedLease()
    assert lease.command(0.0, msg(0.0), True, None) == 0.0
    assert lease.command(0.01, msg(0.02), True, None) == 0.02
    assert lease.command(0.11, msg(0.02), True, None) is None
    if cause == "lease_expired":
        assert lease.check(0.27)
    else:
        assert (
            lease.command(
                0.12, msg(0.02), cause != "monitor_exit", cause if cause == "occupancy_stale" else None
            )
            == 0.0
        )
    assert lease.command(0.4, msg(0.02), True, None) == 0.0 and lease.tripped
    assert lease.cause == cause


@pytest.mark.parametrize(
    "name", ["rover_fixed", "vacuum_late_1020", "grade_-5_12", "grade_+2_80", "rover_unplugged"]
)
def test_scene_separates_injector_and_rover(tmp_path, name):
    d = config(name)
    tree = ET.parse(world(tmp_path, d))
    robot = ET.parse(tmp_path / "perseverance/model.sdf")
    assert robot.findtext(".//module_name") == "bridge.server_v12"
    assert tree.findtext(".//model[@name='test_fixture']/plugin/module_name") == "scripts.fixture_v12"
    assert robot.findtext(".//sensor[@name='wide']/topic") == (
        "/v12/test/disconnected" if name == "rover_unplugged" else "/v12/wide"
    )
    g = list(map(float, tree.findtext("world/gravity").split()))
    assert math.hypot(*g) == pytest.approx(9.81 if d["profile"] == "vacuum" else 3.721)
    if "grade" in d:
        assert g[0] * d["grade"] < 0


def test_campaign_is_unique_and_includes_out_of_envelope_challenges():
    all_cases = list(scenarios())
    assert len(dict(all_cases)) == len(all_cases)
    assert {c["gap"] for _, c in all_cases if c["mode"] == "late"} == {1.0, 1.002, 1.01, 1.02, 1.05}
