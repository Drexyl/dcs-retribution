"""The kneeboard pages about targets and threats, and what they must not tell."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, Mock

import pytest
from dcs.mapping import Vector2
from dcs.terrain import Caucasus
from PIL import Image

from game import Game
from game.ato import Flight, FlightType
from game.ato.flightwaypoint import FlightWaypoint
from game.ato.flightwaypointtype import FlightWaypointType
from game.intel import IntelLevel
from game.intel.searcharea import SearchArea
from game.missiongenerator import kneeboard
from game.missiongenerator.kneeboard import (
    BriefingPage,
    FlightPlanBuilder,
    KneeboardGenerator,
    KneeboardPage,
    ReconTaskPage,
    SharedTypePage,
    SupportPage,
    TargetPage,
    TaskPage,
    ThreatPage,
)
from game.missiongenerator.targetkneeboards import (
    CHECKLISTS,
    Target,
    known_site,
    mgrs,
    threat_range_text,
    threats_near,
    true_bearing,
)
from game.settings.fog import FogOfWar
from game.theater import MissionTarget, Player
from game.theater.theatergroundobject import SamGroundObject
from .test_fog_of_war import foggy, observe, red_sam
from .test_special_missions import cleared, plan

__all__ = ["foggy", "cleared"]


@pytest.mark.parametrize(
    "lat,lng,expected",
    [
        (40.6892, -74.0445, "18T WL 8073 0469"),
        (48.8583, 2.2945, "31U DQ 4825 1193"),
        (-33.8568, 151.2153, "56H LH 3487 5226"),
    ],
)
def test_grid_references(lat: float, lng: float, expected: str) -> None:
    square, easting, northing = mgrs(lat, lng).rsplit(" ", 2)
    wanted_square, wanted_easting, wanted_northing = expected.rsplit(" ", 2)
    assert square == wanted_square
    assert abs(int(easting) - int(wanted_easting)) <= 5
    assert abs(int(northing) - int(wanted_northing)) <= 5


def data_for(flight: Flight, target: MissionTarget | None = None) -> Any:
    """What the generator knows about a flight."""
    package = SimpleNamespace(
        target=target or flight.package.target, flights=[flight], frequency=None
    )
    return SimpleNamespace(
        package=package,
        flight_type=flight.flight_type,
        aircraft_type=flight.unit_type,
        squadron=flight.squadron,
        waypoints=flight.flight_plan.waypoints,
        callsign="Enfield 1",
        custom_name=None,
        friendly=flight.coalition.player,
        client_units=[object()],
        intra_flight_channel=None,
        flight_id=str(flight.id),
    )


def text_of(page: KneeboardPage, folder: Path) -> str:
    path = folder / "page.png"
    page.write(path)
    with Image.open(path) as image:
        assert image.size == (960, 1080)
    return path.with_suffix(".txt").read_text("utf8")


def generator(game: Game, *flights: Any) -> KneeboardGenerator:
    mission = MagicMock()
    mission.start_time.hour = 12
    found = KneeboardGenerator(mission, game)
    for flight in flights:
        found.add_flight(flight)
    return found


def pages(game: Game, *flights: Any) -> list[KneeboardPage]:
    """Those that aren't on every kneeboard."""
    with pytest.MonkeyPatch.context() as patch:
        # They need the radios of a real mission.
        patch.setattr(kneeboard, "BriefingPage", Mock())
        patch.setattr(kneeboard, "SupportPage", Mock())
        made = generator(game, *flights).generate_flight_kneeboard(flights[0], [])
    return made[2:]


def test_a_known_target_is_drawn(foggy: Game, cleared: None, tmp_path: Path) -> None:
    sam = red_sam(foggy)
    observe(foggy.blue, sam, IntelLevel.IDENTIFIED)
    flight = data_for(plan(foggy, FlightType.KILLBOX), sam)
    target = Target.of(flight)
    assert target is not None and target.site is not None
    text = text_of(TargetPage(flight, target, [], False), tmp_path)
    assert sam.name in text and "Identified" in text and "MGRS" in text
    assert target.site.units[0].name[:20] in text


def test_nothing_unknown_is_drawn(foggy: Game, cleared: None, tmp_path: Path) -> None:
    sam = red_sam(foggy)
    foggy.blue.intel.sites.pop(sam.id, None)
    hunter = plan(foggy, FlightType.KILLBOX)
    assert known_site(foggy.blue, sam) is None
    assert Target.of(data_for(hunter, sam)) is None

    observe(foggy.blue, sam, IntelLevel.SUSPECTED)
    assert known_site(foggy.blue, sam) is None
    area = SearchArea(foggy.blue, sam)
    flight = data_for(hunter, area)
    target = Target.of(flight)
    assert target is not None and target.site is None and target.radius > 0
    text = text_of(TargetPage(flight, target, [], False), tmp_path)
    assert sam.name not in text
    assert target.position != sam.position

    foggy.blue.intel.sites.pop(sam.id, None)
    observe(foggy.blue, sam, IntelLevel.LOCATED)
    site = known_site(foggy.blue, sam)
    assert site is not None and site.units == () and site.main_type == ""
    flight = data_for(hunter, sam)
    target = Target.of(flight)
    assert target is not None
    text = text_of(TargetPage(flight, target, [], False), tmp_path)
    assert "What is there isn't known" in text
    for unit in sam.units:
        assert unit.type_name not in text


def test_a_site_that_moved_is_drawn_where_it_was(foggy: Game) -> None:
    sam = red_sam(foggy)
    observe(foggy.blue, sam, IntelLevel.IDENTIFIED)
    before = known_site(foggy.blue, sam)
    assert before is not None
    sam.position += Vector2(5000, 3000)
    for unit in sam.units:
        unit.position.x += 5000
        unit.position.y += 3000
    after = known_site(foggy.blue, sam)
    assert after is not None and after.position == before.position
    for old, new in zip(before.units, after.units, strict=True):
        assert old.position.distance_to_point(new.position) < 1


def test_threats_are_those_that_are_known(
    foggy: Game, cleared: None, tmp_path: Path
) -> None:
    sam = red_sam(foggy)
    flight = plan(foggy, FlightType.KILLBOX)
    data = data_for(flight)
    data.waypoints = [
        SimpleNamespace(position=sam.position, waypoint_type=w.waypoint_type)
        for w in flight.flight_plan.waypoints
    ]
    foggy.blue.intel.sites.pop(sam.id, None)
    assert sam.name not in [t.site.name for t in threats_near(data)]
    observe(foggy.blue, sam, IntelLevel.IDENTIFIED)
    threat = next(t for t in threats_near(data) if t.site.name == sam.name)
    assert threat.is_in_range and not threat.site.is_range_assumed
    text = text_of(ThreatPage(data, foggy.blue.bullseye, False), tmp_path)
    assert sam.name[:20] in text and "only the sites that we know of" in text


def test_a_leg_through_the_range_counts(foggy: Game, cleared: None) -> None:
    """Even if every waypoint is outside."""
    sam = red_sam(foggy)
    observe(foggy.blue, sam, IntelLevel.IDENTIFIED)
    data = data_for(plan(foggy, FlightType.KILLBOX))
    kind = data.waypoints[1].waypoint_type
    far = sam.max_threat_range().meters * 3
    data.waypoints = [
        SimpleNamespace(
            position=sam.position.point_from_heading(h, far), waypoint_type=kind
        )
        for h in (90, 270)
    ]
    threat = next(t for t in threats_near(data) if t.site.name == sam.name)
    assert threat.is_in_range and threat.leg_text == "0-1" and threat.passes < 100


def test_a_guessed_range_says_so(foggy: Game, cleared: None, tmp_path: Path) -> None:
    sam = red_sam(foggy)
    observe(foggy.blue, sam, IntelLevel.LOCATED)
    site = known_site(foggy.blue, sam)
    assert site is not None and site.is_range_assumed
    assert threat_range_text(site).endswith("?")


def test_bearings_are_true() -> None:
    start = Caucasus().airports["Gudauta"].position
    end = Caucasus().airports["Anapa-Vityazevo"].position
    assert true_bearing(start, end) == pytest.approx(310, abs=1.5)


def test_variants_of_a_type_keep_their_pages(
    foggy: Game, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(kneeboard, "kneeboards_dir", lambda: tmp_path)
    (tmp_path / "kneeboards").mkdir()
    generator: Any = KneeboardGenerator.__new__(KneeboardGenerator)
    generator.mission = Mock()
    generator.mission.custom_kneeboards = defaultdict(list)
    kind = SimpleNamespace(id="F-16C_50")
    generator.pages_by_airframe = lambda: {
        Mock(dcs_unit_type=kind): [Mock(), Mock()] for _ in range(2)
    }
    generator.generate()
    paths = [c.args[1] for c in generator.mission.add_aircraft_kneeboard.call_args_list]
    assert len(set(paths)) == 4


def test_a_shared_flight_plan_names_no_targets(foggy: Game) -> None:
    here = red_sam(foggy).position
    waypoints: Any = [
        FlightWaypoint(n, FlightWaypointType.INGRESS_STRIKE, p)
        for n, p in (("HOME", here), ("IGUANA", here.point_from_heading(0, 9000)))
    ]
    units: Any = Mock()
    for name in ("distance_long", "distance_short", "speed", "mass"):
        getattr(units, name).return_value = 5.0
    for hidden in (False, True):
        builder = FlightPlanBuilder(
            foggy.conditions.start_time, units, hide_route=hidden
        )
        for number, waypoint in enumerate(waypoints):
            waypoint.pretty_name = waypoint.name
            waypoint.min_fuel = 5000
            waypoint.tot = foggy.conditions.start_time + timedelta(minutes=20 * number)
            builder.add_waypoint(number, waypoint)
        row = builder.build()[-1]
        assert ("IGUANA" in row[1]) is not hidden
        assert (row[3:6] == ["-", "-", "-"]) is hidden
        assert (row[-1] == "") is hidden


@pytest.mark.parametrize("hidden", (False, True))
def test_shared_pages_keep_names_and_fuel_to_themselves(
    foggy: Game,
    cleared: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    hidden: bool,
) -> None:
    monkeypatch.setattr(BriefingPage, "airfield_info_row", lambda *_: ["-"] * 6)
    monkeypatch.setattr(SupportPage, "format_frequency", lambda *_: "251")
    data = data_for(plan(foggy, FlightType.KILLBOX))
    data.departure = data.arrival = data.divert = None
    data.bingo_fuel, data.joker_fuel = 5400, 6400
    data.laser_codes, data.units = [], []
    data.custom_name = data.package.custom_name = "Kill IGUANA"
    data.package.package_description = "Killbox"
    data.package.time_over_target = foggy.conditions.start_time
    now = foggy.conditions.start_time
    weather, bullseye = foggy.conditions.weather, foggy.blue.bullseye
    text = text_of(
        BriefingPage(data, bullseye, weather, now, False, {}, hide_route=hidden),
        tmp_path,
    )
    assert ("Bingo" in text) is not hidden
    text += text_of(
        SupportPage(data, [data], [], [], [], [], now, False, hide_route=hidden),
        tmp_path,
    )
    assert text.count("IGUANA") == (0 if hidden else 5)


def test_flights_get_the_pages_they_need(foggy: Game, cleared: None) -> None:
    sam = red_sam(foggy)
    observe(foggy.blue, sam, IntelLevel.IDENTIFIED)

    def kinds(task: FlightType, target: MissionTarget | None = None) -> set[type]:
        return {type(p) for p in pages(foggy, data_for(plan(foggy, task), target))}

    assert {TaskPage, TargetPage} <= kinds(FlightType.KILLBOX, sam)
    assert {ReconTaskPage, TaskPage, TargetPage} <= kinds(FlightType.BDA, sam)
    assert TaskPage in kinds(FlightType.MEDEVAC)
    assert TargetPage not in kinds(FlightType.MEDEVAC)
    assert TargetPage not in kinds(FlightType.HVA_CAP)


def test_the_enemy_reads_nothing_on_a_shared_type(foggy: Game, cleared: None) -> None:
    sam = red_sam(foggy)
    observe(foggy.blue, sam, IntelLevel.IDENTIFIED)
    ours = data_for(plan(foggy, FlightType.KILLBOX), sam)
    theirs = SimpleNamespace(**{**vars(ours), "friendly": Player.RED})
    assert [type(p) for p in pages(foggy, ours, theirs)] == [SharedTypePage]
    theirs.client_units = []
    assert TargetPage in [type(p) for p in pages(foggy, ours, theirs)]
    foggy.settings.dynamic_slots = True
    assert [type(p) for p in pages(foggy, ours, theirs)] == [SharedTypePage]
    foggy.settings.dynamic_slots = False
    theirs.client_units = [object()]
    foggy.settings.fog_of_war = FogOfWar.OFF
    assert TargetPage in [type(p) for p in pages(foggy, ours, theirs)]
    foggy.settings.fog_of_war = FogOfWar.FULL


@pytest.mark.parametrize("task", list(CHECKLISTS), ids=lambda t: t.value)
def test_every_checklist_fits(foggy: Game, task: FlightType, tmp_path: Path) -> None:
    flight: Any = SimpleNamespace(
        callsign="Enfield 1",
        flight_type=task,
        waypoints=[],
        package=SimpleNamespace(flights=[]),
        flight_id="",
    )
    text = text_of(TaskPage(flight, False), tmp_path)
    assert text.count("\n") < 25
