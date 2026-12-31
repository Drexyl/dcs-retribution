"""Checks that the test missions for DCS are sound, as far as that works without DCS."""

from __future__ import annotations

from pathlib import Path

from tests.missiongenerator.dcsworld import DcsWorld
from .make_missions import make_cohorts_mission, make_scripted_groups_mission

AIRFIELDS = """
    mock.add_airbase("Kobuleti", 24, -317962, 635633, 2, 2)
    mock.add_airbase("Senaki-Kolkhi", 23, -281782, 647279, 2, 2)
"""


def results(world: DcsWorld) -> dict[str, bool]:
    return {r.name: r.passed for r in world.eval("TEST.results").values()}


def test_scripted_groups_mission(tmp_path: Path) -> None:
    (tmp_path / "Logs").mkdir()
    world = DcsWorld(make_scripted_groups_mission(tmp_path), tmp_path)
    world.advance(5)
    assert world.eval("RECKONING.results.spawned.count") == 6
    world.advance(800)
    passed = results(world)
    for name, result in passed.items():
        # Nothing moves or shoots here, and there are no triggers.
        if name.startswith(("ids", "late", "trigger waits")):
            assert result, name
    assert len(passed) == 20
    assert not [e for e in world.errors if "script error" in e or "RECKONING|" in e]
    report = tmp_path / "Logs/reckoning-test-1-scripted-groups.txt"
    assert "PASS ids: Scripted ship" in report.read_text()


def test_cohorts_mission(tmp_path: Path) -> None:
    world = DcsWorld(make_cohorts_mission(tmp_path), tmp_path, AIRFIELDS)
    world.advance(1200)
    passed = results(world)
    # Ground units never get anywhere here, but Moose has created everything.
    for name in ("brigade starts", "airwing starts", "airwing takes off"):
        assert passed[name], name
        assert passed[f"{name}: control"], name
    assert passed["loss of a reserve is counted"]
    details = " ".join(world.lines_with("FAIL brigade carries out an order"))
    assert "nothing was created" not in details
    assert not [e for e in world.errors if "script error" in e or "RECKONING|" in e]
