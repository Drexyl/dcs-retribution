"""The mission types that DCS:Reckoning added, from planning to their results."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest

from game import Game
from game.ato import Flight, FlightType, Package
from game.ato.flightplans.landingmission import LandingMissionFlightPlan
from game.ato.flightplans.onstation import (
    ElintFlightPlan,
    HvaCapFlightPlan,
    OnStationFlightPlan,
)
from game.ato.flightstate import Completed
from game.ato.flightstate.navigating import Navigating
from game.ato.newertasks import SIMILAR
from game.ato.starttype import StartType
from game.commander.missionproposals import ProposedFlight, ProposedMission
from game.commander.objectivefinder import ObjectiveFinder
from game.commander.packagefulfiller import PackageFulfiller
from game.commands.flightediting import tasks_against
from game.dcs.aircrafttype import AircraftType
from game.intel import IntelLevel, IntelSource
from game.intel.collector import IntelCollector
from game.migrator import Migrator
from game.missiongenerator.aircraft.aircraftbehavior import AircraftBehavior
from game.missiongenerator.scriptedgroups import ScriptedGroupsOption
from game.profiling import MultiEventTracer
from game.sim.specialmissions import SpecialMissionResults
from game.squadrons import Squadron
from game.theater import Airfield, MissionTarget, Player, TheaterGroundObject
from game.theater.controlpoint import RunwayStatus
from .test_fog_of_war import foggy, observe, red_sam
from .test_reckoning_mission import convoy_campaign, fly, script_errors

__all__ = ["foggy", "convoy_campaign"]

NEW_TASKS = list(SIMILAR)


@pytest.fixture
def damaged_base(campaign: Game) -> Iterator[Airfield]:
    base = next(
        cp
        for cp in campaign.theater.controlpoints
        if isinstance(cp, Airfield) and cp.captured.is_blue and not list(cp.squadrons)
    )
    base.runway_status.damage()
    base.runway_status.begin_repair()
    yield base
    base._runway_status = RunwayStatus()


def targets(game: Game) -> Iterator[MissionTarget]:
    theater = game.theater
    yield from theater.conflicts()
    yield from game.blue.transfers.convoys
    yield from theater.controlpoints
    yield from theater.ground_objects


def add_flight(
    game: Game, squadron: Squadron, target: MissionTarget, task: FlightType, size: int
) -> Flight:
    package = Package(target, game.db.flights, auto_asap=True)
    flight = Flight(package, squadron, size, task, StartType.IN_FLIGHT, None)
    package.add_flight(flight)
    flight.recreate_flight_plan()
    package.set_tot_asap(game.conditions.start_time)
    game.blue.ato.add_package(package)
    return flight


def plan(game: Game, task: FlightType, size: int = 1) -> Flight:
    """Plans a flight against the first target that the interface offers it for."""
    problems = []
    capable = [
        s
        for s in game.blue.air_wing.iter_squadrons()
        if s.capable_of(task) and s.untasked_aircraft >= size
    ]
    assert capable, f"Nobody can fly {task}"
    for target in targets(game):
        possible = set(target.mission_types(Player.BLUE))
        if FlightType.SPECIAL_FORCES in possible:
            # There are no missile launchers in this campaign. Any site will do.
            possible.add(FlightType.SCUD_HUNT)
        if task not in possible:
            continue
        for squadron in capable:
            if squadron.location is target:
                continue
            try:
                return add_flight(game, squadron, target, task, size)
            except Exception as ex:
                game.blue.ato.packages[:] = [
                    p for p in game.blue.ato.packages if p.flights
                ]
                problems.append(f"{target.name} {squadron}: {ex!r}")
    raise AssertionError(f"{task}: {problems[:5]}")


@pytest.fixture
def cleared(campaign: Game) -> Iterator[None]:
    campaign.blue.ato.clear()
    yield
    campaign.blue.ato.clear()


@pytest.mark.parametrize("task", NEW_TASKS, ids=lambda t: t.value)
def test_every_new_mission_can_be_planned(
    convoy_campaign: Game, damaged_base: Airfield, cleared: None, task: FlightType
) -> None:
    flight = plan(convoy_campaign, task)
    points = flight.flight_plan.waypoints
    assert len(points) >= 4
    assert flight.flight_plan.startup_time() is not None
    if isinstance(flight.flight_plan, LandingMissionFlightPlan):
        zone = flight.flight_plan.layout.landing_zone
        assert convoy_campaign.theater.is_on_land(zone.position)
    if isinstance(flight.flight_plan, OnStationFlightPlan):
        layout = flight.flight_plan.layout
        track = layout.patrol_start.position.distance_to_point(
            layout.patrol_end.position
        )
        assert track > 1000


def test_new_missions_work_in_dcs(
    convoy_campaign: Game, damaged_base: Airfield, cleared: None, tmp_path: Path
) -> None:
    game = convoy_campaign
    flights = {task: plan(game, task) for task in NEW_TASKS}
    flown = fly(game, tmp_path, ScriptedGroupsOption.NONE)
    flown.world.advance(120)
    assert script_errors(flown.world) == []
    data = flown.world.eval("RECKONING.data.flights")
    found = {str(f.task): f for f in data.values() if f.side == 2}
    for task, flight in flights.items():
        entry = found[task.value]
        assert str(entry.mission.id) == str(flight.id), task
        assert entry.mission.radius >= 1000
    assert found["BDA"].recon is not None
    assert "missions" in flown.debrief().state_data.reckoning.working_modules


def test_older_missions_are_not_changed(campaign: Game) -> None:
    """An aircraft's file decides. Only what it doesn't mention follows from others."""
    for aircraft in AircraftType.iter_all():
        tasks = aircraft.task_priorities
        if FlightType.MEDEVAC in tasks:
            assert aircraft.helicopter and FlightType.CSAR in tasks
        for task, similar in SIMILAR.items():
            # The files of many fighters have a value for interceptions.
            if task in tasks and task is not FlightType.INTERCEPTION:
                assert any(s in tasks for s in similar), (aircraft, task)


def test_players_can_fly_each_of_them(campaign: Game) -> None:
    for task in NEW_TASKS:
        assert any(
            a.flyable and task in a.task_priorities for a in AircraftType.iter_all()
        ), task


def test_listening_stays_out_of_reach(convoy_campaign: Game, cleared: None) -> None:
    flight = plan(convoy_campaign, FlightType.ELINT)
    assert isinstance(flight.flight_plan, ElintFlightPlan)
    threats = convoy_campaign.threat_zone_for(Player.RED)
    start = flight.flight_plan.layout.patrol_start.position
    end = flight.flight_plan.layout.patrol_end.position
    assert not threats.threatened_by_air_defense(start.midpoint(end))


def test_tankers_are_protected_where_they_are(
    convoy_campaign: Game, cleared: None
) -> None:
    game = convoy_campaign
    squadron = next(
        s
        for s in game.blue.air_wing.iter_squadrons()
        if s.capable_of(FlightType.AEWC) and s.untasked_aircraft
    )
    base = next(
        cp
        for cp in game.theater.controlpoints
        if FlightType.AEWC in cp.mission_types(Player.BLUE)
    )
    awacs = add_flight(game, squadron, base, FlightType.AEWC, 1)
    cap = plan(game, FlightType.HVA_CAP)
    assert isinstance(cap.flight_plan, HvaCapFlightPlan)
    station: Any = awacs.flight_plan.layout
    middle = station.patrol_start.position.midpoint(station.patrol_end.position)
    layout = cap.flight_plan.layout
    distance = middle.distance_to_point(
        layout.patrol_start.position.midpoint(layout.patrol_end.position)
    )
    assert distance <= 25 * 1852 + 1


def results(
    game: Game, flights: list[Flight], success: list[Flight], **extra: Any
) -> SpecialMissionResults:
    debriefing = Mock()
    debriefing.state_data.reckoning.working_modules = ("missions",)
    debriefing.state_data.reckoning.tasks = [
        SimpleNamespace(id=str(f.id), result="success") for f in success
    ]
    debriefing.unit_map.aircraft = {
        str(i): SimpleNamespace(flight=f) for i, f in enumerate(flights)
    }
    debriefing.front_line_losses = extra.get("losses", [])
    debriefing.air_losses.surviving_flight_members.return_value = 1
    return SpecialMissionResults(game, debriefing)


def test_medevac_brings_crews_home(convoy_campaign: Game, cleared: None) -> None:
    game = convoy_campaign
    flight = plan(game, FlightType.MEDEVAC)
    blue, red = (
        next(cp for cp in game.theater.controlpoints if cp.captured is side)
        for side in (Player.BLUE, Player.RED)
    )
    losses = [
        SimpleNamespace(origin=o, unit_type=SimpleNamespace(price=p))
        for o, p in ((blue, 8), (blue, 4), (blue, 4), (blue, 4), (red, 20))
    ]
    before = game.blue.budget
    results(game, [flight], [], losses=losses).commit()
    assert game.blue.budget == before
    results(game, [flight], [flight], losses=losses).commit()
    # Three crews, those of the most valuable vehicles, at a quarter of the price.
    assert game.blue.budget == pytest.approx(before + 4)


def test_engineers_repair_a_runway_faster(
    convoy_campaign: Game, damaged_base: Airfield, cleared: None
) -> None:
    game = convoy_campaign
    flight = plan(game, FlightType.RUNWAY_REPAIR)
    assert flight.package.target is damaged_base
    results(game, [flight, flight], [flight]).commit()
    # Once a turn, however many come.
    assert damaged_base.runway_status.repair_turns_remaining == 2
    results(game, [flight], [flight]).commit()
    # At the end of this turn, not before.
    assert damaged_base.runway_status.repair_turns_remaining == 1
    assert damaged_base.runway_status.damaged


def test_engineers_are_not_free_repairs(
    convoy_campaign: Game, damaged_base: Airfield, cleared: None
) -> None:
    game = convoy_campaign
    flight = plan(game, FlightType.RUNWAY_REPAIR)
    # Nobody paid for a repair yet.
    damaged_base.runway_status.damage()
    results(game, [flight], [flight]).commit()
    assert damaged_base.runway_status.needs_repair
    assert FlightType.RUNWAY_REPAIR not in damaged_base.mission_types(Player.BLUE)
    game.settings.plan_special_missions = True
    offered = ObjectiveFinder(game, Player.BLUE).special_missions()
    assert FlightType.RUNWAY_REPAIR not in {task for task, _ in offered}


def test_flights_that_turned_back_did_nothing(
    convoy_campaign: Game, damaged_base: Airfield, cleared: None
) -> None:
    game = convoy_campaign
    flight = plan(game, FlightType.RUNWAY_REPAIR)
    outcome = results(game, [], [])
    flight.set_state(Navigating(flight, game.settings, 1))
    flight.abort()
    outcome.commit()
    # Still so once it is home.
    flight.set_state(Completed(flight, game.settings))
    outcome.commit()
    assert damaged_base.runway_status.repair_turns_remaining == 4


@pytest.mark.parametrize("task", NEW_TASKS, ids=lambda t: t.value)
def test_dcs_accepts_every_aircraft_for_them(
    campaign: Game, monkeypatch: pytest.MonkeyPatch, task: FlightType
) -> None:
    monkeypatch.setattr(AircraftBehavior, "configure_behavior", Mock())
    monkeypatch.setattr(AircraftBehavior, "configure_eplrs", Mock())
    behavior = AircraftBehavior(task, Mock())
    found = [a for a in AircraftType.iter_all() if task in a.task_priorities]
    assert found
    for aircraft in found:
        flight: Any = SimpleNamespace(
            unit_type=aircraft,
            flight_type=task,
            is_hercules=False,
            roster=SimpleNamespace(members=[]),
        )
        behavior.apply_to(flight, Mock())


def test_bombers_do_not_control_attacks(campaign: Game) -> None:
    bomber = AircraftType.named("B-52H Stratofortress")
    assert not bomber.capable_of(FlightType.FAC_A)
    assert bomber.capable_of(FlightType.STRIKE)


def test_a_save_loses_tasks_that_dcs_cannot_do(convoy_campaign: Game) -> None:
    game = convoy_campaign
    squadron = next(
        s
        for s in game.blue.air_wing.iter_squadrons()
        if not s.capable_of(FlightType.MEDEVAC)
    )
    others = set(squadron.auto_assignable_mission_types)
    squadron.auto_assignable_mission_types.add(FlightType.MEDEVAC)
    Migrator(game, is_liberation=False)
    assert squadron.auto_assignable_mission_types == others


def test_a_mission_that_cannot_be_planned_is_dropped(
    convoy_campaign: Game, cleared: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not the whole turn."""
    game = convoy_campaign
    monkeypatch.setattr(game.theater, "is_on_land", lambda *_, **__: False)
    before = [s.untasked_aircraft for s in game.blue.air_wing.iter_squadrons()]
    front = next(iter(game.theater.conflicts()))
    mission = ProposedMission(front, [ProposedFlight(FlightType.MEDEVAC, 1)])
    fulfiller = PackageFulfiller(
        game.blue, game.theater, game.db.flights, game.settings
    )
    now = game.conditions.start_time
    tracer = MultiEventTracer()
    assert fulfiller.plan_mission(mission, 1, now, tracer) is None
    after = [s.untasked_aircraft for s in game.blue.air_wing.iter_squadrons()]
    assert after == before


def test_convoys_that_are_switched_off_need_no_escort(convoy_campaign: Game) -> None:
    game = convoy_campaign
    game.settings.plan_special_missions = True

    def offered() -> set[FlightType]:
        finder = ObjectiveFinder(game, Player.BLUE)
        return {task for task, _ in finder.special_missions()}

    assert FlightType.CONVOY_ESCORT in offered()
    game.settings.perf_disable_convoys = True
    try:
        assert FlightType.CONVOY_ESCORT not in offered()
    finally:
        game.settings.perf_disable_convoys = False


def test_the_list_of_tasks_tells_no_secrets(foggy: Game) -> None:
    sam = red_sam(foggy)
    target: Any = SimpleNamespace(
        mission_types=lambda _: [FlightType.BAI, FlightType.SCUD_HUNT]
    )
    monkey = pytest.MonkeyPatch()
    with monkey.context() as patch:
        patch.setattr("game.intel.knowledge.site_of", lambda _: sam)
        observe(foggy.blue, sam, IntelLevel.LOCATED)
        assert tasks_against(target, foggy.blue) == [FlightType.BAI]
        observe(foggy.blue, sam, IntelLevel.IDENTIFIED)
        assert FlightType.SCUD_HUNT in tasks_against(target, foggy.blue)


def test_special_forces_watch_for_some_turns(foggy: Game, cleared: None) -> None:
    game = foggy
    flight = plan(game, FlightType.SPECIAL_FORCES)
    target = flight.package.target
    assert isinstance(target, TheaterGroundObject)
    game.blue.intel.sites.clear()
    results(game, [flight], [flight]).commit()
    (team,) = game.blue.intel.teams
    assert team.until == game.turn + 3
    game.blue.ato.clear()
    IntelCollector(game).collect_standing(game.blue)
    report = game.blue.intel.sites[target.id]
    assert report.level is IntelLevel.ASSESSED
    assert report.source is IntelSource.SPECIAL_FORCES
    # The team walks home in the end.
    team = replace(team, until=game.turn - 1)
    game.blue.intel.teams = [team]
    IntelCollector(game).collect_standing(game.blue)
    assert game.blue.intel.teams == []


def test_the_planner_adds_them_with_spare_aircraft(convoy_campaign: Game) -> None:
    game = convoy_campaign
    game.settings.plan_special_missions = True
    offered = {
        task for task, _ in ObjectiveFinder(game, Player.BLUE).special_missions()
    }
    assert {FlightType.MEDEVAC, FlightType.HVA_CAP, FlightType.FAC_A} <= offered
    game.settings.plan_special_missions = False
    assert not list(ObjectiveFinder(game, Player.BLUE).special_missions())
    game.settings.plan_special_missions = True
