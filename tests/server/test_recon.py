"""Reconnaissance flights, from planning to what they bring home."""

from __future__ import annotations

import json
import math
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from dcs import Point
from dcs.planes import F_14B
from dcs.terrain import Caucasus

from game import Game
from game.ato import Flight, FlightType, Package
from game.ato.closestairfields import ObjectiveDistanceCache
from game.ato.flightplans.recon import ReconFlightPlan, search_legs
from game.ato.flightstate import Completed
from game.ato.flightwaypointtype import FlightWaypointType
from game.ato.starttype import StartType
from game.commander.objectivefinder import ObjectiveFinder
from game.commander.theatercommander import TheaterCommander
from game.dcs.aircrafttype import AircraftType
from game.intel import IntelLevel, IntelSource, knowledge_of
from game.intel.collector import IntelCollector
from game.intel.searcharea import SearchArea
from game.missiongenerator.kneeboard import ReconTaskPage
from game.missiongenerator.scriptedgroups import ScriptedGroupsOption
from game.profiling import MultiEventTracer
from game.server.auth import AccountId
from game.sim import GameUpdateEvents
from game.squadrons import Squadron
from game.theater import MissionTarget, OffMapSpawn, Player
from game.utils import Heading, meters
from .test_fog_of_war import foggy, observe, red_sam, sites
from .conftest import Browsers
from .test_reckoning_mission import Flown, fly, script_errors

__all__ = ["foggy"]


@pytest.fixture
def squadron(foggy: Game) -> Squadron:
    return next(
        s
        for s in foggy.blue.air_wing.iter_squadrons()
        if s.capable_of(FlightType.RECON)
        and not s.aircraft.helicopter
        and s.untasked_aircraft >= 2
    )


@pytest.fixture
def planned(foggy: Game) -> Iterator[list[Package]]:
    """Removes the packages that a test adds here."""
    packages: list[Package] = []
    yield packages
    for package in packages:
        foggy.blue.ato.remove_package(package)


def plan(
    game: Game, squadron: Squadron, target: MissionTarget, planned: list[Package]
) -> Flight:
    package = Package(target, game.db.flights, auto_asap=True)
    flight = Flight(package, squadron, 2, FlightType.RECON, StartType.COLD, None)
    package.add_flight(flight)
    flight.recreate_flight_plan()
    package.set_tot_asap(game.conditions.start_time)
    game.blue.ato.add_package(package)
    planned.append(package)
    return flight


# Flight plans.


@pytest.mark.parametrize("radius", [3000, 12000, 18000, 24000])
@pytest.mark.parametrize("heading", [0, 77, 200])
def test_a_search_covers_the_area(radius: float, heading: int) -> None:
    center = Point(1000, 2000, Caucasus())
    reach = 9260
    legs = search_legs(center, radius, Heading(heading), reach)
    assert len(legs) <= 3
    for bearing in range(0, 360, 15):
        for part in (0.0, 0.5, 0.99):
            spot = center.point_from_heading(bearing, radius * part)
            assert min(distance_to_leg(spot, *leg) for leg in legs) <= reach
    for leg in legs:
        for end in leg:
            assert end.distance_to_point(center) <= radius * 1.42
    # Down one and back up the next.
    for (_, end), (start, _) in zip(legs, legs[1:]):
        assert end.distance_to_point(start) <= 2 * radius


def test_a_search_never_turns_back() -> None:
    center = Point(0, 0, Caucasus())
    for start, end in search_legs(center, 20000, Heading(0), 9260, begin=9000):
        assert min(start.x, end.x) >= -9001
    assert len(search_legs(center, 20000, Heading(0), 9260, max_legs=1)) == 1


def distance_to_leg(spot: Point, a: Point, b: Point) -> float:
    dx, dy = b.x - a.x, b.y - a.y
    length = dx * dx + dy * dy
    t = ((spot.x - a.x) * dx + (spot.y - a.y) * dy) / length if length else 0.0
    t = max(0.0, min(1.0, t))
    return math.hypot(spot.x - a.x - t * dx, spot.y - a.y - t * dy)


def test_a_known_site_is_flown_over(
    foggy: Game, squadron: Squadron, planned: list[Package]
) -> None:
    sam = red_sam(foggy)
    observe(foggy.blue, sam, IntelLevel.LOCATED)
    flight = plan(foggy, squadron, sam, planned)
    assert isinstance(flight.flight_plan, ReconFlightPlan)
    (photo,) = flight.flight_plan.layout.targets
    assert photo.position == sam.position
    assert photo.flyover
    assert photo.name == f"PHOTO {sam.name}"


def test_a_search_gives_nothing_away(
    foggy: Game, squadron: Squadron, planned: list[Package], browsers: Browsers
) -> None:
    sam = red_sam(foggy)
    observe(foggy.blue, sam, IntelLevel.SUSPECTED)
    client = browsers.signed_in(AccountId.BLUE_COMMANDER)
    created = client.post(
        "/api/planning/packages",
        json={"side": "Blue", "kind": "tgo", "target_id": str(sam.id)},
        headers={"If-Match": str(foggy.turn)},
    )
    assert created.status_code == 200, created.text
    package = next(
        p for p in foggy.blue.ato.packages if str(p.id) == created.json()["package_id"]
    )
    planned.append(package)
    area = package.target
    assert isinstance(area, SearchArea)
    known = knowledge_of(foggy.blue, sam)
    assert known is not None and area.position == known.position
    flight = Flight(package, squadron, 2, FlightType.RECON, StartType.COLD, None)
    package.add_flight(flight)
    flight.recreate_flight_plan()
    for waypoint in flight.flight_plan.waypoints:
        assert waypoint.position.distance_to_point(sam.position) > 1
    editor = client.get(f"/api/planning/packages/{package.id}").text
    ato = client.get("/api/ato/").text
    assert "Suspected air defenses" in editor and "Suspected air defenses" in ato
    for text in (editor, ato):
        assert not text.count(sam.name) and not text.count(str(sam.position.x))


def test_only_searches_can_be_sent_to_a_suspected_site(foggy: Game) -> None:
    sam = red_sam(foggy)
    observe(foggy.blue, sam, IntelLevel.SUSPECTED)
    tasks = set(SearchArea(foggy.blue, sam).mission_types(Player.BLUE))
    assert FlightType.RECON in tasks
    assert not tasks & {FlightType.STRIKE, FlightType.DEAD, FlightType.SEAD}
    assert FlightType.RECON in sam.mission_types(Player.BLUE)
    assert FlightType.RECON not in sam.mission_types(Player.RED)


def test_areas_do_not_share_distances(foggy: Game) -> None:
    # They are all called the same.
    areas = []
    for tgo in sites(foggy, Player.RED):
        observe(foggy.blue, tgo, IntelLevel.SUSPECTED)
        areas.append(SearchArea(foggy.blue, tgo))
    for area in areas:
        airfields = ObjectiveDistanceCache.get_closest_airfields(area)
        assert airfields.target == area


def test_the_run_is_timed(
    foggy: Game, squadron: Squadron, planned: list[Package]
) -> None:
    sam = red_sam(foggy)
    observe(foggy.blue, sam, IntelLevel.SUSPECTED)
    flight = plan(foggy, squadron, SearchArea(foggy.blue, sam), planned)
    layout = flight.flight_plan.layout
    points = [layout.ingress, *layout.targets, layout.split]
    times = [flight.flight_plan.tot_for_waypoint(w) for w in points]
    assert None not in times
    assert times == sorted(times) and len(set(times)) == len(times)  # type: ignore


# Planning.


def recon_packages(game: Game, side: Player) -> list[Package]:
    return [
        p
        for p in game.coalition_for(side).ato.packages
        if p.primary_task is FlightType.RECON
    ]


def replan(game: Game) -> None:
    game.blue.ato.clear()
    game.blue.air_wing.reset()
    TheaterCommander(game, Player.BLUE).plan_missions(
        game.conditions.start_time, MultiEventTracer()
    )


@pytest.fixture
def replannable(foggy: Game, campaign_file: Path) -> Iterator[Game]:
    packages = list(foggy.blue.ato.packages)
    untasked = {s: s.untasked_aircraft for s in foggy.blue.air_wing.iter_squadrons()}
    yield foggy
    foggy.blue.ato.clear()
    foggy.blue.ato.packages.extend(packages)
    for s, count in untasked.items():
        s.untasked_aircraft = count


def test_suspected_sites_come_first(foggy: Game) -> None:
    for tgo in sites(foggy, Player.RED):
        observe(foggy.blue, tgo, IntelLevel.IDENTIFIED)
    finder = ObjectiveFinder(foggy, Player.BLUE)
    assert not [t for t in finder.recon_targets() if not hasattr(t, "runway_status")]
    sam = red_sam(foggy)
    del foggy.blue.intel.sites[sam.id]
    observe(foggy.blue, sam, IntelLevel.SUSPECTED)
    assert SearchArea(foggy.blue, sam) in finder.recon_targets()


def test_off_map_bases_are_not_photographed(foggy: Game) -> None:
    spawns = [c for c in foggy.theater.enemy_points() if isinstance(c, OffMapSpawn)]
    assert spawns
    targets = ObjectiveFinder(foggy, Player.BLUE).recon_targets()
    assert targets and not set(targets) & set(spawns)


def test_nothing_to_look_for_without_fog(
    foggy: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    from game.settings.fog import FogOfWar

    monkeypatch.setattr(foggy.settings, "fog_of_war", FogOfWar.OFF)
    assert ObjectiveFinder(foggy, Player.BLUE).recon_targets() == []


def test_the_commander_sends_reconnaissance(replannable: Game) -> None:
    game = replannable
    for tgo in sites(game, Player.RED):
        observe(game.blue, tgo, IntelLevel.SUSPECTED)
    game.settings.max_recon_flights = 2
    replan(game)
    packages = recon_packages(game, Player.BLUE)
    assert 1 <= len(packages) <= 2
    for package in packages:
        assert package.primary_flight is not None
        assert package.primary_flight.count == 2
    game.settings.max_recon_flights = 0
    replan(game)
    assert recon_packages(game, Player.BLUE) == []


# Aircraft.


def test_reconnaissance_aircraft_are_preferred() -> None:
    order = [a.dcs_id for a in AircraftType.priority_list_for_task(FlightType.RECON)]
    assert order.index("Su-24MR") < order.index("F-14B") < order.index("F-16C_50")
    assert "A-10C_2" not in order and "E-3A" not in order


def test_the_tomcat_carries_tarps(foggy: Game, monkeypatch: pytest.MonkeyPatch) -> None:
    from game.ato.loadouts import Loadout

    names = list(Loadout.default_loadout_names_for(FlightType.RECON))
    assert names[0] == "Retribution Recon"
    for path in Path("resources/customized_payloads").glob("F-14*.lua"):
        text = path.read_text(encoding="utf-8")
        if path.stem != "F-14A":
            assert text.count("{F14-TARPS}") == text.count('"Retribution Recon"') == 1


def test_squadrons_get_the_new_task(squadron: Squadron) -> None:
    state = dict(squadron.__dict__)
    del state["recon_auto_assign_seeded"]
    old = Squadron.__new__(Squadron)
    old.__setstate__(state)
    assert not old.recon_auto_assign_seeded
    old.auto_assignable_mission_types = set()
    old.enable_recon_if_capable()
    assert old.auto_assignable_mission_types == {FlightType.RECON}


# The mission and its results.


@pytest.fixture
def flown(
    foggy: Game,
    squadron: Squadron,
    planned: list[Package],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Flown:
    sam = red_sam(foggy)
    observe(foggy.blue, sam, IntelLevel.LOCATED)
    for coalition in foggy.coalitions:
        for package in coalition.ato.packages:
            # Only the reconnaissance flight may bring something back.
            monkeypatch.setattr(package, "flights", [])
    plan(foggy, squadron, sam, planned)
    foggy.blue.intel.sites.clear()
    return fly(foggy, tmp_path, ScriptedGroupsOption.NONE)


def group_name(flown: Flown) -> str:
    flights = flown.world.eval("RECKONING.data.flights")
    (name,) = [n for n, f in flights.items() if f.task == "Recon"]
    return str(name)


def test_the_mission_knows_the_photo_run(flown: Flown) -> None:
    sam = red_sam(flown.game)
    data = flown.world.eval("RECKONING.data")
    flight = data.flights[group_name(flown)]
    assert flight.recon.points[1].x == pytest.approx(sam.position.x)
    assert flight.recon.range == 9260
    assert flight.players is False
    site = data.sites[str(sam.id)]
    assert site.kind == "air defenses"
    assert flown.world.eval("RECKONING.modules.recon.state") == "running"
    statics = [n for s in data.sites.values() for n in s.statics.values()]
    exists = flown.world.eval(
        "function(name) return StaticObject.getByName(name) ~= nil end"
    )
    assert statics and [n for n in statics if not exists(n)] == []
    assert script_errors(flown.world) == []


def test_pictures_reach_the_campaign(flown: Flown) -> None:
    game, world, sam = flown.game, flown.world, red_sam(flown.game)
    debriefing = flown.debrief()
    IntelCollector(game).after_mission(debriefing)
    # They never got there. The rest of what is known comes from the crew's eyes.
    sources = {r.source for r in game.blue.intel.sites.values()}
    assert IntelSource.PHOTO not in sources

    world.execute(f"""
        local unit = Group.getByName({json.dumps(group_name(flown))}):getUnit(1)
        unit.x, unit.y, unit.alt = {sam.position.x}, {sam.position.y}, 6000
        """)
    before = len(game.informations)
    IntelCollector(game).after_mission(flown.debrief())
    report = game.blue.intel.sites[sam.id]
    assert report.level is IntelLevel.ASSESSED
    assert report.source is IntelSource.PHOTO
    (message,) = [
        i for i in game.informations[before:] if i.title == "Reconnaissance pictures"
    ]
    assert sam.name in message.text and message.side is Player.BLUE
    del game.informations[before:]


def test_results_without_the_scripts(flown: Flown) -> None:
    """The plan decides if the plugin is off or failed."""
    game, sam = flown.game, red_sam(flown.game)
    flown.world.execute('RECKONING.modules.recon:shut_down("failed")')
    before = len(game.informations)
    IntelCollector(game).after_mission(flown.debrief())
    assert game.blue.intel.sites[sam.id].source is IntelSource.PHOTO
    del game.informations[before:]


def test_flights_that_were_over_before_the_mission(
    flown: Flown, monkeypatch: pytest.MonkeyPatch
) -> None:
    game, sam = flown.game, red_sam(flown.game)
    (flight,) = [f for p in game.blue.ato.packages for f in p.flights]
    state = Completed(flight, game.settings)
    monkeypatch.setattr(flight, "state", state)
    before = len(game.informations)
    IntelCollector(game).after_mission(flown.debrief())
    assert game.blue.intel.sites[sam.id].source is IntelSource.PHOTO
    del game.informations[before:]


def test_kneeboard_page(flown: Flown, tmp_path: Path) -> None:
    from game.missiongenerator.aircraft.flightdata import FlightData

    (flight,) = [f for p in flown.game.blue.ato.packages for f in p.flights]
    page = ReconTaskPage.__new__(ReconTaskPage)
    data: Any = FlightData.__new__(FlightData)
    data.waypoints = flight.flight_plan.waypoints
    data.callsign, data.custom_name = "Colt 1", None
    data.aircraft_type = flight.unit_type
    page.__init__(data, True, False)  # type: ignore
    assert len(list(page.photo_points)) == 1
    assert "Task TARS" in page.instructions[0]
    page.write(tmp_path / "page.png")
    assert (tmp_path / "page.png").stat().st_size > 0


def test_the_tasking_can_be_picked_by_hand(foggy: Game) -> None:
    base = next(cp for cp in foggy.theater.enemy_points() if not cp.is_fleet)
    assert FlightType.RECON in base.mission_types(Player.BLUE)
    own = next(cp for cp in foggy.theater.player_points())
    assert FlightType.RECON not in own.mission_types(Player.BLUE)
    assert FlightWaypointType(38) is FlightWaypointType.INGRESS_RECON
