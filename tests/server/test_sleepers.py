"""Which ground groups of a real campaign may sleep, and the scripts that time scripts."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import Mock

import pytest
from dcs.vehicles import AirDefence, Armor, Unarmed

from game import Game
from game.data.radar_db import UNITS_WITH_RADAR
from game.missiongenerator.airdefence import AirDefenceData, AirDefenceEngine
from game.missiongenerator.missiondata import MissionData
from game.missiongenerator.movers import Mover, MoverKind
from game.missiongenerator.reckoningdata import ReckoningData
from game.missiongenerator.sleepers import SleeperData, may_sleep
from game.plugins import LuaPluginManager
from game.settings import Settings
from game.sim.missionsimulation import MissionSimulation
from game.theater import TheaterGroundObject
from game.theater.iadsnetwork.iadsrole import IadsRole
from game.theater.theatergroundobject import (
    CoastalSiteGroundObject,
    MissileSiteGroundObject,
    NavalGroundObject,
    VehicleGroupGroundObject,
)
from game.transfers import Convoy
from tests.missiongenerator.dcsworld import DcsWorld

ON = "Wake up 25 NM from aircraft and 10 NM from helicopters"


@pytest.mark.parametrize(
    "unit_type, expected",
    [
        (Armor.T_90, True),
        (Unarmed.Ural_375, True),
        (AirDefence.ZU_23_Emplacement, True),
        (AirDefence.ZSU_23_4_Shilka, False),  # has a radar
        (AirDefence.Strela_1_9P31, False),  # shoots missiles
        (AirDefence.HEMTT_C_RAM_Phalanx, False),  # shoots at missiles
        (AirDefence.HQ_7_LN_P, False),  # the campaign knows nothing about it
        (AirDefence.KS_19, True),
        (AirDefence.Kub_1S91_str, False),
        (AirDefence.x_1L13_EWR, False),
    ],
)
def test_vehicles_that_others_need_stay_awake(unit_type: Any, expected: bool) -> None:
    assert may_sleep(unit_type) is expected


def sleepers(
    game: Game,
    skynet: bool = True,
    commanders: int = 0,
    masters: int = 0,
    targets: tuple[TheaterGroundObject, ...] = (),
) -> dict[str, bool]:
    game.settings.plugins["skynetiads"] = skynet
    game.settings.tactical_commander_count = commanders
    game.settings.game_masters_count = masters
    flights = [SimpleNamespace(package=SimpleNamespace(target=t)) for t in targets]
    data = SleeperData(
        game,
        cast(MissionData, SimpleNamespace(flights=flights)),
        AirDefenceData(game).all_group_names(),
    )
    return {entry["group"]: entry["guns"] for entry in data.as_lua()}


def groups_of(game: Game) -> dict[str, Any]:
    return {
        group.group_name: group
        for tgo in game.theater.ground_objects
        for group in tgo.groups
    }


def test_air_defence_network_stays_awake(campaign: Game) -> None:
    found = sleepers(campaign)
    assert found
    assert not AirDefenceData(campaign).all_group_names() & set(found)
    groups = groups_of(campaign)
    for name in found:
        group = groups[name]
        assert not isinstance(
            group.ground_object,
            (MissileSiteGroundObject, CoastalSiteGroundObject, NavalGroundObject),
        )
        assert not {u.type for u in group.units if u.alive} & UNITS_WITH_RADAR


def test_guns_sleep_only_if_skynet_does_not_use_them(campaign: Game) -> None:
    network = AirDefenceData(campaign).all_group_names()
    group = next(
        g
        for name, g in groups_of(campaign).items()
        if name in network and g.iads_role is IadsRole.EWR and g.units[0].is_vehicle
    )
    types = [u.type for u in group.units]
    try:
        for unit in group.units:
            unit.type = AirDefence.ZU_23_Emplacement
        assert group.group_name not in sleepers(campaign, skynet=True)
        assert sleepers(campaign, skynet=False)[group.group_name] is True
    finally:
        for unit, unit_type in zip(group.units, types):
            unit.type = unit_type


def test_commanders_can_give_orders(campaign: Game) -> None:
    def sides(names: Iterable[str]) -> set[bool]:
        groups = groups_of(campaign)
        return {groups[n].ground_object.control_point.captured.is_blue for n in names}

    assert sides(sleepers(campaign)) == {True, False}
    assert sides(sleepers(campaign, commanders=1)) == {False}
    assert sides(sleepers(campaign, masters=1)) == {False}


@pytest.mark.parametrize("commanders", [0, 1])
def test_convoys_that_stay_awake(commanders: int) -> None:
    convoy = Mock(spec=Convoy)
    convoy.name = "Convoy 1"
    mover = Mover("Convoy 1", MoverKind.CONVOY, 1, [], 10, can_sleep=True)
    other = Mover("Convoy 2", MoverKind.CONVOY, 1, [], 10, can_sleep=True)
    blue = Mover("Convoy 3", MoverKind.CONVOY, 2, [], 10, can_sleep=True)
    flight = SimpleNamespace(package=SimpleNamespace(target=convoy))
    data = ReckoningData.__new__(ReckoningData)
    settings = Settings(tactical_commander_count=commanders, game_masters_count=0)
    data.game = cast(Game, SimpleNamespace(settings=settings))
    data.mission_data = cast(
        MissionData, SimpleNamespace(movers=[mover, other, blue], flights=[flight])
    )
    movers = data._movers()
    assert not movers["Convoy 1"]["can_sleep"]
    assert movers["Convoy 2"]["can_sleep"]
    assert movers["Convoy 3"]["can_sleep"] is (commanders == 0)


def test_targets_and_the_dead_are_left_out(campaign: Game) -> None:
    found = sleepers(campaign)
    tgo = next(
        t
        for t in campaign.theater.ground_objects
        if isinstance(t, VehicleGroupGroundObject)
        and any(g.group_name in found for g in t.groups)
    )
    names = {g.group_name for g in tgo.groups}
    assert not names & set(sleepers(campaign, targets=(tgo,)))
    units = list(tgo.units)
    try:
        for unit in units:
            unit.alive = False
        assert not names & set(sleepers(campaign))
    finally:
        for unit in units:
            unit.alive = True


def fly(game: Game, folder: Path, **options: Any) -> DcsWorld:
    LuaPluginManager.load_settings(game.settings)
    game.settings.plugins["reckoning"] = True
    game.settings.plugins["skynetiads"] = True
    for name, value in options.items():
        cast(dict[str, Any], game.settings.plugins)[f"reckoning.{name}"] = value
    LuaPluginManager.load_settings(game.settings)
    simulation = MissionSimulation(game)
    simulation.begin_simulation()
    simulation.generate_miz(folder / "mission.miz")
    world = DcsWorld(folder / "mission.miz", folder)
    world.advance(60)
    return world


def test_a_mission_with_both(campaign: Game, tmp_path: Path) -> None:
    world = fly(
        campaign,
        tmp_path,
        sleepers=ON,
        profiler=True,
        airDefence=AirDefenceEngine.SKYNET.value,
    )
    listed = {s.group for s in world.eval("RECKONING.data.sleepers").values()}
    assert listed
    # Whatever TIRESIAS has touched, among all groups of the mission.
    touched = world.eval("""(function()
        local names = {}
        for name, group in pairs(mock.groups) do
            local hidden = group.ai_on ~= nil
            for _, command in ipairs(group.commands) do
                hidden = hidden or command.id == "SetInvisible"
            end
            if hidden then names[name] = true end
        end
        return names
    end)()""")
    assert set(touched) and set(touched) <= listed
    timed = set(world.eval("RECKONING_PROFILER.entries"))
    assert {"base", "skynetiads", "reckoning: sleepers", "MOOSE TIRESIAS"} <= timed
    loaded = {e.name for e in world.eval("RECKONING_PROFILER.loaded").values()}
    assert {"base", "reckoning", "skynetiads"} <= loaded
    errors = [e for e in world.errors if "RECKONING" in e or "script error" in e]
    assert errors + world.lines_with("Error in FSM handler") == []


def test_neither_is_there_by_default(campaign: Game, tmp_path: Path) -> None:
    world = fly(campaign, tmp_path, sleepers="Off", profiler=False)
    assert world.eval("RECKONING.data.sleepers") is None
    assert world.eval("RECKONING_PROFILER") is None
    assert world.eval("RECKONING.modules.sleepers.state") == "off"
    assert world.eval("RECKONING.modules.profiler.state") == "off"
