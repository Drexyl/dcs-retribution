"""Generates a real mission, runs its scripts and reads the results back."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from game import Game
from game.dcs.groundunittype import GroundUnitType
from game.debriefing import Debriefing
from game.intel import IntelLevel, IntelStore
from game.missiongenerator.airdefence import AirDefenceEngine
from game.missiongenerator.scriptedgroups import ScriptedGroup, ScriptedGroupsOption
from game.plugins import LuaPluginManager
from game.reckoningresults import ReckoningResults
from game.reservepools import aircraft_pool_id, vehicle_pool_id
from game.settings.fog import FogOfWar
from game.sim import GameUpdateEvents
from game.sim.missionresultsprocessor import MissionResultsProcessor
from game.sim.missionsimulation import MissionSimulation
from game.theater import Player
from game.theater.theatergroundobject import (
    GenericCarrierGroundObject,
    ShipGroundObject,
)
from game.transfers import TransferOrder
from tests.missiongenerator.dcsworld import DcsWorld


@dataclass
class Flown:
    game: Game
    simulation: MissionSimulation
    world: DcsWorld
    folder: Path

    def debrief(self) -> Debriefing:
        self.world.advance(20)
        debriefing = self.simulation.debrief_current_state(self.folder / "state.json")
        assert debriefing is not None
        return debriefing


def fly(game: Game, folder: Path, option: ScriptedGroupsOption) -> Flown:
    LuaPluginManager.load_settings(game.settings)
    game.settings.plugins["reckoning"] = True
    game.settings.set_plugin_option("reckoning.scriptedGroups", option.value)
    simulation = MissionSimulation(game)
    simulation.begin_simulation()
    simulation.generate_miz(folder / "mission.miz")
    world = DcsWorld(folder / "mission.miz", folder)
    world.advance(10)
    return Flown(game, simulation, world, folder)


def script_errors(world: DcsWorld) -> list[str]:
    return [e for e in world.errors if "RECKONING" in e or "script error" in e]


@pytest.fixture(scope="module")
def convoy_campaign(campaign: Game) -> Game:
    """The campaign with a convoy of one side under way."""
    for origin in campaign.theater.player_points():
        for destination in origin.convoy_routes:
            if destination.captured.is_blue:
                unit_type = next(
                    t for t in campaign.blue.faction.frontline_units if t.dcs_unit_type
                )
                assert isinstance(unit_type, GroundUnitType)
                origin.base.commission_units({unit_type: 4})
                campaign.blue.transfers.new_transfer(
                    TransferOrder(origin, destination, {unit_type: 3}, Player.BLUE),
                    campaign.conditions.start_time,
                )
                campaign.blue.transfers.plan_transports(
                    campaign.conditions.start_time, GameUpdateEvents()
                )
                assert any(True for _ in campaign.blue.transfers.convoys)
                return campaign
    raise AssertionError("The campaign has no road between two Blue bases")


@pytest.fixture(scope="module")
def flown(
    convoy_campaign: Game, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Flown]:
    yield fly(
        convoy_campaign, tmp_path_factory.mktemp("flown"), ScriptedGroupsOption.SITES
    )


def test_every_group_is_created(flown: Flown) -> None:
    assert script_errors(flown.world) == []
    spawned = flown.world.eval("RECKONING.results.spawned")
    assert spawned["count"] > 10
    assert len(list(spawned.failed)) == 0
    assert len(list(spawned.renumbered)) == 0
    # Nothing that the campaign expects may be missing, whoever creates it.
    assert flown.simulation.unit_map is not None
    for name, mapping in flown.simulation.unit_map.theater_objects.items():
        exists = flown.world.eval(
            "function(name) return (Unit.getByName(name)"
            " or StaticObject.getByName(name)) ~= nil end"
        )(name)
        assert exists, f"{name} is missing"
    for name in flown.simulation.unit_map.convoys:
        assert flown.world.eval("function(n) return Unit.getByName(n) ~= nil end")(name)


def test_results_belong_to_their_mission(flown: Flown) -> None:
    flown.world.advance(20)
    path = flown.folder / "state.json"
    assert json.loads(path.read_text())["mission_id"] == flown.simulation.mission_id
    assert flown.simulation.debrief_current_state(path) is not None
    other = flown.folder / "other.json"
    other.write_text('{"mission_id": "of a mission that was given up"}')
    assert flown.simulation.debrief_current_state(other) is None


def test_moving_groups_are_looked_after(flown: Flown) -> None:
    movers = flown.world.eval("RECKONING.data.movers")
    kinds = {name: mover.kind for name, mover in movers.items()}
    for convoy in flown.game.blue.transfers.convoys:
        assert kinds[convoy.name] == "convoy"
    # Carriers and their escorts stay on course.
    for cp in flown.game.theater.controlpoints:
        for tgo in cp.ground_objects:
            for group in tgo.groups:
                if isinstance(tgo, GenericCarrierGroundObject):
                    assert group.group_name not in kinds
                elif isinstance(tgo, ShipGroundObject) and group.group_name in kinds:
                    assert kinds[group.group_name] == "fleet"
    assert len(list(flown.world.eval("RECKONING.movement.movers"))) == len(kinds)


def test_scripted_groups_are_not_in_the_mission_file(flown: Flown) -> None:
    names = [
        group.name
        for coalition in flown.world.eval("mission.coalition").values()
        for country in coalition.country.values()
        for kind in ("vehicle", "ship")
        if country[kind] is not None
        for group in country[kind].group.values()
    ]
    assert len(names) == len(set(names))
    convoys = {c.name for c in flown.game.blue.transfers.convoys}
    assert convoys
    assert not convoys & set(names)


def test_convoy_losses_count(flown: Flown) -> None:
    assert flown.simulation.unit_map is not None
    name = next(iter(flown.simulation.unit_map.convoys))
    flown.world.eval("mock.destroy")(name)
    debriefing = flown.debrief()
    assert len(list(debriefing.convoy_losses)) == 1


def test_data_describes_the_campaign(flown: Flown) -> None:
    data = flown.world.eval("RECKONING.data")
    theater = flown.game.theater
    assert len(list(data.bases)) == len(theater.controlpoints)
    assert data.turn == flown.game.turn
    assert data.fog == "off"
    assert data.intel is None
    assert data.radio[2].frequency != data.radio[1].frequency
    assert len(list(data.fronts)) == len(list(theater.conflicts()))
    assert len(list(data.routes)) > 0
    sites = sum(len(cp.ground_objects) for cp in theater.controlpoints)
    assert len(list(data.sites)) == sites
    squadrons = {
        str(s.id): s
        for c in (flown.game.blue, flown.game.red)
        for s in c.air_wing.iter_squadrons()
    }
    for id_, squadron in squadrons.items():
        assert data.squadrons[id_].owned == squadron.owned_aircraft
    for pool in data.pools.values():
        assert pool["count"] > 0
    # The campaign's own flights can't be taken over.
    assert len(list(data.flights)) > 0
    for name in data.flights:
        assert flown.world.eval("RECKONING.claims").owners[name] is None
        assert data.owners[name] == "campaign"


def process(flown: Flown, results: dict[str, Any]) -> None:
    state = {"mission_ended": True, "reckoning": {"version": 1, **results}}
    debriefing = flown.simulation.debrief(json.loads(json.dumps(state)))
    processor = MissionResultsProcessor(flown.game)
    processor.commit_reserve_losses(debriefing, GameUpdateEvents())


def test_reserve_losses_come_off_the_inventory(flown: Flown) -> None:
    squadron = next(
        s for s in flown.game.blue.air_wing.iter_squadrons() if s.owned_aircraft > 2
    )
    cp, unit_type = next(
        (cp, t)
        for cp in flown.game.theater.controlpoints
        for t, count in cp.base.armor.items()
        if count > 0
    )
    owned, destroyed = squadron.owned_aircraft, squadron.destroyed_aircraft
    armor = cp.base.armor[unit_type]
    process(
        flown,
        {
            "reserves": [
                {"pool": aircraft_pool_id(squadron), "drawn": 2, "lost": 2},
                {"pool": vehicle_pool_id(cp, unit_type), "drawn": 999, "lost": 999},
                {"pool": "aircraft/unknown", "drawn": 1, "lost": 1},
            ]
        },
    )
    assert squadron.owned_aircraft == owned - 2
    assert squadron.destroyed_aircraft == destroyed + 2
    assert cp.base.armor[unit_type] == 0
    assert armor > 0


def test_reserves_are_not_lost_twice(
    flown: Flown, monkeypatch: pytest.MonkeyPatch
) -> None:
    unit_map = flown.simulation.unit_map
    assert unit_map is not None
    tasked = {id(p) for c in flown.game.coalitions for p in c.ato.packages}
    name, squadron = next(
        (name, unit.flight.squadron)
        for name, unit in unit_map.aircraft.items()
        if id(unit.flight.package) not in tasked
    )
    monkeypatch.setattr(squadron, "untasked_aircraft", 3)
    monkeypatch.setattr(squadron, "owned_aircraft", 10)
    monkeypatch.setattr(squadron, "destroyed_aircraft", 0)
    reserves = [{"pool": aircraft_pool_id(squadron), "size": 3, "drawn": 3, "lost": 3}]
    state = {
        "mission_ended": True,
        "unit_lost_events": [name],
        "reckoning": {"version": 1, "reserves": reserves},
    }
    debriefing = flown.simulation.debrief(json.loads(json.dumps(state)))
    processor = MissionResultsProcessor(flown.game)
    processor.commit_air_losses(debriefing)
    assert squadron.owned_aircraft == 9
    processor.commit_reserve_losses(debriefing, GameUpdateEvents())
    # One of the three stood on the ramp when it was destroyed.
    assert squadron.owned_aircraft == 7


def test_live_intel_is_filed_for_the_side_that_found_it(
    convoy_campaign: Game, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    game = convoy_campaign
    monkeypatch.setattr(game.settings, "fog_of_war", FogOfWar.FULL)
    for coalition in game.coalitions:
        monkeypatch.setattr(coalition, "intel", IntelStore(started=True))
    enemy = next(
        t
        for cp in game.theater.controlpoints
        if cp.captured.is_red
        for t in cp.ground_objects
        if any(t.units)
    )
    own = next(
        t
        for cp in game.theater.controlpoints
        if cp.captured.is_blue
        for t in cp.ground_objects
    )
    for coalition in game.coalitions:
        for package in coalition.ato.packages:
            # Only what the scripts report may count here.
            monkeypatch.setattr(package, "flights", [])
    flown = fly(game, tmp_path, ScriptedGroupsOption.NONE)
    assert len(list(flown.world.eval("RECKONING.data.intel[2]"))) == 0
    flown.world.eval(
        "function(site, own) local r = RECKONING.results "
        'r:add_intel(2, site, "identified", "DRONE") '
        'r:add_intel(2, own, "identified", "DRONE") '
        'r:add_intel(2, "nonsense", "identified", "DRONE") end'
    )(str(enemy.id), str(own.id))
    from game.intel.collector import IntelCollector

    IntelCollector(game).after_mission(flown.debrief())
    assert set(game.blue.intel.sites) == {enemy.id}
    assert game.blue.intel.sites[enemy.id].level is IntelLevel.IDENTIFIED
    assert game.red.intel.sites == {}


def test_nothing_moves_by_default(convoy_campaign: Game, tmp_path: Path) -> None:
    flown = fly(convoy_campaign, tmp_path, ScriptedGroupsOption.NONE)
    assert flown.world.eval("RECKONING.results.spawned.count") == 0
    assert script_errors(flown.world) == []


@pytest.mark.parametrize(
    "data",
    [
        None,
        [],
        "text",
        {},
        {"version": 99, "tasks": [{"id": "a", "result": "success"}]},
        {"version": 1, "intel": {}, "reserves": None, "spawned": [], "modules": 3},
        {
            "version": 1,
            "intel": [None, {}, {"side": 3, "site": str(uuid4())}, {"side": 2}],
            "reserves": [{"pool": "a", "drawn": 1, "lost": -1}, 4],
            "stock": [{"base": "x", "item": "fuel", "amount": 1}],
            "deliveries": [[]],
            "tasks": [{"id": "a", "result": "great"}],
            "modules": [{"name": "a"}, "b"],
        },
    ],
)
def test_malformed_results_are_ignored(data: Any) -> None:
    assert ReckoningResults.from_json(data) == ReckoningResults()


def test_results_are_read() -> None:
    base, transfer = uuid4(), uuid4()
    results = ReckoningResults.from_json(
        {
            "version": 1,
            "stock": [{"base": str(base), "item": "fuel", "amount": 5}],
            "deliveries": [{"transfer": str(transfer), "base": str(base), "amount": 2}],
            "tasks": [{"id": "a", "result": "partial", "detail": "half"}],
            "modules": [
                {"name": "naval", "state": "failed", "errors": 5},
                {"name": "recon", "state": "running", "errors": 0},
            ],
            "spawned": {"count": 1, "failed": ["SAM"], "renumbered": []},
        }
    )
    assert results.stock[0].base == base
    assert results.deliveries[0].transfer == transfer
    assert results.tasks[0].detail == "half"
    assert results.failed_modules == ("naval",)
    assert results.working_modules == ("recon",)
    assert results.missing_groups == ("SAM",)


def test_moose_replaces_skynet(campaign: Game, tmp_path: Path) -> None:
    before = dict(campaign.settings.plugins)
    campaign.settings.set_plugin_option(
        "reckoning.airDefence", AirDefenceEngine.MOOSE.value
    )
    try:
        flown = fly(campaign, tmp_path, ScriptedGroupsOption.NONE)
    finally:
        campaign.settings.plugins = before
        LuaPluginManager.load_settings(campaign.settings)
    world = flown.world
    assert world.eval("SkynetIADS") is None
    world.advance(60)
    assert script_errors(world) == []
    data = world.eval("RECKONING.data.air_defence")
    assert data.engine == "moose"
    for side in (1, 2):
        network = world.eval("RECKONING.airdefence.networks")[side]
        # Every site of the campaign is in the mission, and only its own side has it.
        assert len(list(network.sites)) == len(
            {s.group for s in data[side].sites.values()}
        )
        for name in network.sites:
            assert (
                world.eval("function(n) return Group.getByName(n):getCoalition() end")(
                    name
                )
                == side
            )
            assert (
                world.eval("RECKONING.claims").owner(
                    world.eval("RECKONING.claims"), name
                )
                == "airdefence"
            )
    red = {s.group for s in data[1].sites.values()}
    assert red
