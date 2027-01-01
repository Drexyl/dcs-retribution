"""Alert fighters and Red's ground control in a real mission of a real campaign."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from game import Game
from game.ato.flight import Flight
from game.ato.loadouts import Loadout
from game.data.weapons import Pylon
from game.plugins import LuaPluginManager
from game.sim.missionsimulation import MissionSimulation
from tests.missiongenerator.dcsworld import DcsWorld
from .test_reckoning_mission import script_errors

RED, BLUE = 1, 2


@dataclass
class Mission:
    game: Game
    simulation: MissionSimulation
    folder: Path
    available_before: dict[str, int]

    def run(self) -> DcsWorld:
        airbases = "\n".join(
            f"mock.add_airbase([[{cp.dcs_airport.name}]], {cp.dcs_airport.id}, "
            f"{cp.position.x}, {cp.position.y}, {BLUE if cp.captured.is_blue else RED}, "
            f"{BLUE if cp.captured.is_blue else RED})"
            for cp in self.game.theater.controlpoints
            if cp.dcs_airport is not None
        )
        world = DcsWorld(
            self.folder / "mission.miz",
            self.folder,
            airbases + """
            function raid(name, id, side, x, y, watcher, ...)
                local units = {}
                for i, unit in ipairs({ ... }) do
                    units[i] = { name = unit, unitId = id * 100 + i, type = "F-16C_50",
                        x = x, y = y + i * 100, alt = 6000, heading = 0, skill = "High" }
                end
                coalition.addGroup(mock.side_country(side), 0, { name = name,
                    groupId = id, x = x, y = y, task = "CAP", units = units,
                    route = { points = { { x = x, y = y, alt = 6000, speed = 200,
                        type = "Turning Point", action = "Turning Point",
                        task = { id = "ComboTask", params = { tasks = {} } } } } } })
                mock.detected[watcher] = { ... }
            end
            -- One of Blue's flights is for a player.
            for _, country in pairs(mission.coalition.blue.country) do
                for _, group in pairs(country.plane and country.plane.group or {}) do
                    if string.find(group.name, "BARCAP") and not group.uncontrolled then
                        PLAYER_FLIGHT = PLAYER_FLIGHT or group
                    end
                end
            end
            PLAYER_FLIGHT.units[1].skill = "Client"
            function mock.side_country(side)
                for name, id in pairs(country.id) do
                    if coalition.getCountryCoalition(id) == side then return id end
                end
            end
            function park(side)
                for _, jet in ipairs(RECKONING.data.alert) do
                    if jet.side == side then
                        Group.getByName(jet.group):getUnit(1).on_ground = true
                    end
                end
            end
            function started(side)
                local names = {}
                for _, jet in ipairs(RECKONING.data.alert) do
                    local group = Group.getByName(jet.group)
                    for _, command in ipairs(group and group.commands or {}) do
                        if jet.side == side and command.id == "Start" then
                            names[#names + 1] = jet.group
                        end
                    end
                end
                return names
            end
            function watcher(side)
                return RECKONING.data.air_defence[side].radars[1].group
            end
            function base_of(group)
                for _, jet in ipairs(RECKONING.data.alert) do
                    if jet.group == group then return RECKONING.data.bases[jet.base] end
                end
            end
            function take_off(name)
                local unit = Group.getByName(name):getUnit(1)
                mock.event({ id = world.event.S_EVENT_ENGINE_STARTUP, initiator = unit })
                mock.advance(5)
                unit.on_ground, unit.alt, unit.speed = false, 3000, 250
                mock.event({ id = world.event.S_EVENT_TAKEOFF, initiator = unit })
            end
            """,
        )
        world.execute("park(1) park(2)")
        world.advance(40)
        assert script_errors(world) == []
        return world


def two_missiles(flight: Flight) -> Loadout:
    """The tests have no loadouts, because these are in the user's folder."""
    pylons = {
        p.number: next(iter(sorted(p.allowed, key=lambda w: w.clsid)))
        for p in list(Pylon.iter_pylons(flight.unit_type))[:2]
    }
    return Loadout("Test", dict(pylons), None)


@pytest.fixture(scope="module")
def mission(
    campaign: Game, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Mission]:
    folder = tmp_path_factory.mktemp("alert")
    before = dict(campaign.settings.plugins)
    settings = campaign.settings
    LuaPluginManager.load_settings(settings)
    settings.plugins["reckoning"] = True
    settings.set_plugin_option("reckoning.redGci", True)
    settings.set_plugin_option("reckoning.blueAlert", True)
    settings.set_plugin_option("reckoning.blueAwacs", True)
    try:
        simulation = MissionSimulation(campaign)
        simulation.begin_simulation()
        squadrons = list(campaign.blue.air_wing.iter_squadrons())
        available = {str(s.id): s.untasked_crewed_aircraft for s in squadrons}
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(Loadout, "default_for", staticmethod(two_missiles))
            simulation.generate_miz(folder / "mission.miz")
        yield Mission(campaign, simulation, folder, available)
    finally:
        settings.plugins = before
        LuaPluginManager.load_settings(settings)


def alert(world: DcsWorld, side: int) -> list[Any]:
    return [j for j in world.eval("RECKONING.data.alert").values() if j["side"] == side]


def test_idle_fighters_are_armed_in_pairs(mission: Mission) -> None:
    world = mission.run()
    bases = world.eval("RECKONING.data.bases")
    for side, names in ((BLUE, {"Kobuleti", "Kutaisi"}), (RED, {"Anapa-Vityazevo"})):
        jets = alert(world, side)
        by_base: dict[str, int] = {}
        for jet in jets:
            name = bases[jet.base].name
            by_base[name] = by_base.get(name, 0) + 1
            template = world.eval("function(n) return Group.getByName(n).template end")(
                jet.group
            )
            assert template.uncontrolled
            assert len(list(template.route.points)) == 2
            payload = template.units[1].payload
            assert len(list(payload.pylons)) == 2
            assert payload.fuel > 0
        assert names <= set(by_base)
        assert set(by_base.values()) <= {2, 4}
    assert len(list(world.eval("started(1)"))) == 0
    assert len(list(world.eval("started(2)"))) == 0


def test_parked_aircraft_leave_their_pilots_free(mission: Mission) -> None:
    for squadron in mission.game.blue.air_wing.iter_squadrons():
        assert (
            squadron.untasked_crewed_aircraft
            == mission.available_before[str(squadron.id)]
        )


def test_blue_scrambles_against_a_raid(mission: Mission) -> None:
    world = mission.run()
    kutaisi = next(
        cp for cp in mission.game.theater.controlpoints if cp.name == "Kutaisi"
    )
    x, y = kutaisi.position.x + 80000, kutaisi.position.y
    world.execute(f"raid('Raid', 9000, 1, {x}, {y}, watcher(2), 'R1', 'R2')")
    world.advance(120)
    assert script_errors(world) == []
    started = list(world.eval("started(2)").values())
    assert len(started) == 2
    assert world.eval("base_of")(started[0]).name == "Kutaisi"
    # One pair is enough for two aircraft.
    world.advance(120)
    assert len(list(world.eval("started(2)"))) == 2
    # The campaign counts the loss of real aircraft without the reserve's help.
    pools = [
        p
        for p in world.eval("RECKONING.reserves:export()").values()
        if p["drawn"] == 2 and p["lost"] == 0
    ]
    assert len(pools) == 1
    for name in started:
        world.eval("take_off")(name)
    world.advance(120)
    world.execute("""
        flight = RECKONING.alert.sorties[2][1].jets[1].flight
        flight:PassingWaypoint(flight:GetWaypointNext())
        mock.advance(30)
        raid_id = Group.getByName("Raid"):getID()
    """)
    text = str(
        world.eval(
            "UTILS.OneLineSerialize(flight:GetGroup():GetDCSObject().current_task)"
        )
    )
    assert "AttackGroup" in text
    assert str(world.eval("raid_id")) in text
    assert script_errors(world) == []

    # They go home when nothing is left of the raid.
    world.execute("mock.destroy('R1') mock.destroy('R2')")
    world.advance(300)
    task = world.eval("function(n) return Group.getByName(n).current_task end")(
        started[0]
    )
    text = str(world.eval("UTILS.OneLineSerialize")(task))
    assert "Land" in text or "Orbit" in text
    assert "AttackGroup" not in text
    assert script_errors(world) == []


def test_losses_of_alert_fighters_count(mission: Mission) -> None:
    world = mission.run()
    name = alert(world, BLUE)[0].group
    world.execute(f"mock.destroy(Group.getByName([[{name}]]):getUnit(1):getName())")
    world.advance(30)
    debriefing = mission.simulation.debrief_current_state(mission.folder / "state.json")
    assert debriefing is not None
    assert len(debriefing.air_losses.player) == 1


def test_red_scrambles_and_is_guided(mission: Mission) -> None:
    world = mission.run()
    anapa = next(cp for cp in mission.game.theater.controlpoints if "Anapa" in cp.name)
    x, y = anapa.position.x - 90000, anapa.position.y
    world.execute(f"raid('Raid', 9000, 2, {x}, {y}, watcher(1), 'B1', 'B2')")
    world.advance(120)
    assert script_errors(world) == []
    started = list(world.eval("started(1)").values())
    assert len(started) == 2
    # Nothing happens until both are in the air.
    world.eval("take_off")(started[0])
    world.advance(60)
    assert world.eval("next(RECKONING.redgci.dispatcher._pool)") is None
    world.eval("take_off")(started[1])
    world.advance(120)
    pool = world.eval("RECKONING.redgci.dispatcher._pool")
    assert {str(p) for p in pool} == set(started)
    assert {pool[n].state for n in started} == {"ENGAGED"}
    engagement = world.eval("select(2, next(RECKONING.redgci.dispatcher._engagements))")
    assert engagement.gci2v2.HomeBaseName == "Anapa-Vityazevo"
    assert script_errors(world) == []
    # Nobody is there to listen, and nothing is created.
    messages = [
        m.text for m in world.eval("mock.messages").values() if "Autolase" not in m.text
    ]
    assert messages == []

    world.execute("mock.destroy('B1') mock.destroy('B2')")
    world.advance(300)
    task = world.eval("function(n) return Group.getByName(n).current_task end")(
        started[0]
    )
    assert "Land" in str(world.eval("UTILS.OneLineSerialize")(task))
    assert len(list(world.eval("started(1)"))) == 2
    assert script_errors(world) == []


SEAT = """
    AWACS_NAME = nil
    for _, flight in ipairs(RECKONING.data.awacs) do
        if flight.side == 2 then AWACS_NAME = flight.group end
    end
    function press(text)
        for key, f in pairs(mock.commands) do
            if f and string.sub(key, -#text) == text then f() return true end
        end
        return false
    end
    function told()
        local texts = {}
        for _, message in ipairs(mock.messages) do
            if message.kind == "group" or message.kind == "coalition" then
                texts[#texts + 1] = message.text
            end
        end
        return table.concat(texts, " / ")
    end
    Group.getByName(AWACS_NAME):getUnit(1).alt = 9000
    PLAYER = Group.getByName(PLAYER_FLIGHT.name):getUnit(1)
    PLAYER.player_name, PLAYER.on_ground, PLAYER.alt = "Maverick", false, 6000
    Group.getByName(PLAYER_FLIGHT.name):activate()
    Group.getByName(AWACS_NAME):activate()
"""


def test_awacs_controls_players(mission: Mission) -> None:
    world = mission.run()
    world.execute(SEAT)
    world.advance(90)
    assert script_errors(world) == []
    assert world.eval("RECKONING.awacs.service") is not None
    assert world.eval("press('/Check In')")
    world.advance(60)
    assert world.eval("press('/Picture')")
    world.advance(60)
    assert "clean" in world.eval("told()").lower()

    world.execute("raid('Raid', 9000, 1, PLAYER.x + 60000, PLAYER.y, AWACS_NAME, 'R1')")
    world.advance(180)
    assert "Alpha Check. Bullseye" in world.eval("told()")
    assert world.eval("press('/Bogey Dope')")
    world.advance(120)
    assert "BRA" in world.eval("told()")
    assert script_errors(world) == []

    # It sees what Blue's radars see, not what every Blue group sees.
    names = set(world.eval("RECKONING.awacs.service.DetectionSet:GetSet()").keys())
    sources = world.eval("RECKONING.airpicture")
    assert names <= set(sources.sources(sources, BLUE).keys())

    # Its loss ends the service.
    world.execute("mock.destroy(Group.getByName(AWACS_NAME):getUnit(1):getName())")
    world.advance(90)
    assert "off the air" in world.eval("told()")
    assert world.eval("RECKONING.awacs.service") is None
    assert not world.eval("press('/Picture')")
    world.advance(200)
    assert script_errors(world) == []


def attack(mission: Mission, world: DcsWorld, base: str, side: int) -> list[str]:
    """Brings a raid of two close to a base, and returns the fighters that start."""
    x, y = next(
        (cp.position.x, cp.position.y)
        for cp in mission.game.theater.controlpoints
        if base in cp.name
    )
    enemy = BLUE if side == RED else RED
    # From where no other airfield of the side is closer.
    x += 60000 if side == BLUE else -60000
    world.execute(f"raid('Raid', 9000, {enemy}, {x}, {y}, watcher({side}), 'E1', 'E2')")
    world.advance(90)
    return started(world, side)


def started(world: DcsWorld, side: int) -> list[str]:
    return list(world.eval(f"started({side})").values())


def engagements(world: DcsWorld) -> list[Any]:
    return list(world.eval("RECKONING.redgci.dispatcher._engagements").values())


@pytest.mark.parametrize("side,base", [(BLUE, "Kutaisi"), (RED, "Anapa")])
def test_fighters_lost_on_the_ground_are_not_sent(
    mission: Mission, side: int, base: str
) -> None:
    world = mission.run()
    world.execute(f"""
        LOST = {{}}
        for _, jet in ipairs(RECKONING.data.alert) do
            local name = RECKONING.data.bases[jet.base].name
            if jet.side == {side} and string.find(name, "{base}") and #LOST < 2 then
                LOST[#LOST + 1] = jet.group
            end
        end
        for _, name in ipairs(LOST) do
            mock.destroy(Group.getByName(name):getUnit(1):getName())
        end
    """)
    sent = attack(mission, world, base, side)
    assert len(sent) == 2
    assert not set(sent) & set(world.eval("LOST").values())
    assert script_errors(world) == []


def test_the_next_pair_follows_one_that_has_landed(mission: Mission) -> None:
    world = mission.run()
    first = attack(mission, world, "Kutaisi", BLUE)
    for name in first:
        world.eval("take_off")(name)
    world.advance(300)
    assert started(world, BLUE) == first
    world.execute("""
        for _, name in ipairs(started(2)) do
            local unit = Group.getByName(name):getUnit(1)
            unit.on_ground = true
            mock.event({ id = world.event.S_EVENT_LAND, initiator = unit })
        end
    """)
    world.advance(600)
    assert len(started(world, BLUE)) == 4
    assert script_errors(world) == []


def test_blue_lets_a_raid_go_that_has_left(mission: Mission) -> None:
    world = mission.run()
    for name in attack(mission, world, "Kutaisi", BLUE):
        world.eval("take_off")(name)
    world.advance(60)
    mission_over = "RECKONING.alert.sorties[2][1].jets[1].mission:IsOver()"
    assert not world.eval(mission_over)
    world.execute("""
        for _, unit in ipairs(Group.getByName("Raid").units) do unit.x = unit.x - 300000 end
    """)
    world.advance(90)
    assert world.eval(mission_over)
    assert script_errors(world) == []


def test_red_goes_for_the_raid_and_not_for_a_tanker_far_away(mission: Mission) -> None:
    world = mission.run()
    world.execute("""
        local base
        for _, candidate in pairs(RECKONING.data.bases) do
            if string.find(candidate.name, "Anapa") then base = candidate end
        end
        raid("Tanker", 9001, 2, base.x - 360000, base.y, watcher(1), "T1")
    """)
    world.advance(60)
    assert started(world, RED) == []
    sent = attack(mission, world, "Anapa", RED)
    world.execute("mock.detected[watcher(1)] = { 'T1', 'E1', 'E2' }")
    assert len(sent) == 2
    for name in sent:
        world.eval("take_off")(name)
    world.advance(120)
    assert [e.gci2v2.Target1Group for e in engagements(world)] == ["Raid"]
    assert script_errors(world) == []


def test_a_lone_red_fighter_still_attacks(mission: Mission) -> None:
    world = mission.run()
    first, second = attack(mission, world, "Anapa", RED)
    world.eval("take_off")(first)
    world.execute(f"mock.destroy(Group.getByName([[{second}]]):getUnit(1):getName())")
    world.advance(90)
    assert [e.f1Name for e in engagements(world)] == [first]
    assert script_errors(world) == []


def test_a_late_red_fighter_is_guided_too(mission: Mission) -> None:
    world = mission.run()
    first, second = attack(mission, world, "Anapa", RED)
    world.eval("take_off")(first)
    world.advance(660)
    assert {e.f1Name for e in engagements(world)} == {first}
    world.eval("take_off")(second)
    world.advance(60)
    # The raid has two aircraft, so both are needed.
    assert {e.f1Name for e in engagements(world)} == {first, second}
    assert script_errors(world) == []


def test_blue_lets_a_raid_go_that_has_landed(mission: Mission) -> None:
    world = mission.run()
    for name in attack(mission, world, "Kutaisi", BLUE):
        world.eval("take_off")(name)
    world.advance(60)
    world.execute("""
        for _, unit in ipairs(Group.getByName("Raid").units) do unit.on_ground = true end
    """)
    world.advance(90)
    assert world.eval("RECKONING.alert.sorties[2][1].jets[1].mission:IsOver()")
    assert script_errors(world) == []


RED_PLAYER = """
    for _, candidate in pairs(RECKONING.data.bases) do
        if string.find(candidate.name, "Anapa") then ANAPA = candidate end
    end
    for name, flight in pairs(RECKONING.data.flights) do
        local group = Group.getByName(name)
        if flight.side == 1 and group and group.category == 0
            and #group.units > 1 and not RED_FLIGHT then
            RED_FLIGHT, flight.task = name, "BARCAP"
            for _, unit in ipairs(group.units) do
                unit.on_ground, unit.alt = false, 5000
                unit.x, unit.y = ANAPA.x + 5000, ANAPA.y
            end
            LEAD = group.units[1]
            LEAD.player_name = "Ivan"
            group:activate()
        end
    end
"""


def test_others_take_over_from_a_red_player_who_lands(mission: Mission) -> None:
    world = mission.run()
    world.execute(RED_PLAYER)
    world.advance(65)
    world.execute("raid('Raid', 9000, 2, ANAPA.x - 60000, ANAPA.y, watcher(1), 'E1')")
    world.advance(90)
    flight = world.eval("RED_FLIGHT")
    assert [e.f1Name for e in engagements(world)] == [flight]
    sent = started(world, RED)
    assert len(sent) == 2
    world.execute("LEAD.on_ground = true")
    for name in sent:
        world.eval("take_off")(name)
    world.advance(120)
    names = {n for e in engagements(world) for n in (e.f1Name, e.f2Name) if n}
    assert names and names <= set(sent)
    assert script_errors(world) == []


def test_the_partner_of_a_red_player_who_lands_may_shoot(mission: Mission) -> None:
    world = mission.run()
    world.execute(RED_PLAYER)
    world.advance(5)
    for name in attack(mission, world, "Anapa", RED):
        world.eval("take_off")(name)
    world.advance(120)
    world.execute("""
        for _, engagement in pairs(RECKONING.redgci.dispatcher._engagements) do
            if engagement.f1Name == RED_FLIGHT then
                PAIR, PARTNER = engagement, Group.getByName(engagement.f2Name)
            end
        end
        LEAD.on_ground, LEAD.x, LEAD.y = true, ANAPA.x, ANAPA.y
        -- In line with the parked player and the raid.
        local unit = PARTNER:getUnit(1)
        unit.x, unit.y, unit.alt = ANAPA.x - 50000, ANAPA.y, 6000
    """)
    world.advance(90)
    assert world.eval("PAIR.gci2v2._gci1:Is('Stopped')")
    assert not world.eval("PAIR.gci2v2._gci2:Is('Stopped')")
    roe = world.eval("PARTNER.options[AI.Option.Air.id.ROE]")
    assert roe != world.eval("AI.Option.Air.val.ROE.WEAPON_HOLD")
    assert script_errors(world) == []


def test_a_red_player_who_is_falling_does_no_harm(mission: Mission) -> None:
    world = mission.run()
    world.execute(RED_PLAYER)
    world.advance(65)
    # MOOSE has forgotten the aircraft, while DCS still knows it.
    world.execute("_DATABASE.UNITS[LEAD:getName()] = nil")
    world.advance(60)
    assert script_errors(world) == []
    for name in attack(mission, world, "Anapa", RED):
        world.eval("take_off")(name)
    world.advance(90)
    assert len(engagements(world)) == 1
    assert script_errors(world) == []


@pytest.mark.parametrize("leaves", [True, False])
def test_red_players_who_land_or_leave_are_not_sent(
    mission: Mission, leaves: bool
) -> None:
    world = mission.run()
    world.execute(RED_PLAYER)
    world.advance(65)
    entry = "RECKONING.redgci.dispatcher._pool[RED_FLIGHT]"
    assert world.eval(entry).isHuman
    if leaves:
        world.execute("LEAD.player_name = nil")
    else:
        world.execute("LEAD.on_ground = true")
    world.advance(60)
    assert world.eval(entry) is None
    attack(mission, world, "Anapa", RED)
    world.advance(60)
    assert world.eval(entry) is None
    assert script_errors(world) == []
