"""Film capture cannot silently change control settings."""

from copy import deepcopy
from xml.etree import ElementTree as ET

import pytest

from scripts.campaign_v13 import startup_lock, truncated_stop
from scripts.studio_v13 import studio
from scripts.world_v13 import config, world


def test_film_world_only_changes_observers_and_shadows(tmp_path):
    old, new = tmp_path / "full", tmp_path / "studio"
    old.mkdir()
    new.mkdir()
    cfg = config("film0")
    a, b = ET.parse(world(old, cfg)), ET.parse(studio(new, cfg))
    for tag in ("world/scene/shadows", "world/light/cast_shadows"):
        a.find(tag).text = "false"
    assert ET.tostring(a.getroot()) == ET.tostring(b.getroot())
    a, b = [ET.parse(root / "perseverance/model.sdf") for root in (old, new)]
    for name in ("external", "rgb"):
        a.find(f".//sensor[@name='{name}']/update_rate").text = "10"
    assert ET.tostring(a.getroot()) == ET.tostring(b.getroot())


def test_primary_world_protected(tmp_path):
    with pytest.raises(ValueError):
        studio(tmp_path, config("loss1001"))


def test_premature_braking_in_film_is_incomplete():
    case = {
        "film": True,
        "complete": True,
        "cases": [{"status": "hazard_stop", "name": "nominal"}],
        "samples": [{"phase": "braking"}],
    }
    assert truncated_stop(case)
    assert not startup_lock(case)
    completed = deepcopy(case)
    completed["samples"].append({"phase": "rest"})
    assert not truncated_stop(completed)


def test_startup_refusal_does_not_count_as_injection():
    assert startup_lock({"complete": True, "cases": [{"name": "locked"}]})
    assert not startup_lock({"complete": True, "cases": [{"name": "crossing"}]})
