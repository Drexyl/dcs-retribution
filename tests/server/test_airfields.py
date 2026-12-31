"""Airfields and carriers of a real campaign, in a mission with players."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from game import Game
from game.ato.flight import Flight
from game.missiongenerator import airoperations
from game.missiongenerator.airoperations import _windows
from game.missiongenerator.kneeboard import BriefingPage, KneeboardGenerator
from game.missiongenerator.reckoningdata import ReckoningData
from game.plugins import LuaPluginManager
from game.sim.missionsimulation import MissionSimulation
from game.theater import Airfield, Player
from tests.missiongenerator.dcsworld import DcsWorld
from .test_reckoning_mission import script_errors

TOWER = "Tower (taxi, take-off and landing clearance)"


class Flown:
    def __init__(self, game: Game, flight: Flight, folder: Path) -> None:
        self.game, self.flight = game, flight
        self.kneeboards: list[KneeboardGenerator] = []
        simulation = MissionSimulation(game)
        simulation.begin_simulation()
        original = KneeboardGenerator.generate

        def generate(generator: KneeboardGenerator) -> None:
            self.kneeboards.append(generator)
            original(generator)

        self.reckoning: list[ReckoningData] = []
        collect = ReckoningData.collect

        def collected(generator: ReckoningData) -> dict[str, Any]:
            self.reckoning.append(generator)
            return collect(generator)

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(KneeboardGenerator, "generate", generate)
            patch.setattr(ReckoningData, "collect", collected)
            simulation.generate_miz(folder / "mission.miz")
        self.world = DcsWorld(folder / "mission.miz", folder)
        self.world.advance(60)


@pytest.fixture(scope="module")
def flown(campaign: Game, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Flown]:
    settings = campaign.settings
    before = dict(settings.plugins)
    LuaPluginManager.load_settings(settings)
    settings.plugins["reckoning"] = True
    settings.plugins["airboss"] = False
    settings.set_plugin_option("reckoning.airfieldControl", TOWER)
    flight = next(
        flight
        for package in campaign.blue.ato.packages
        for flight in package.flights
        if isinstance(flight.departure, Airfield)
        and flight.unit_type.flyable
        and flight.roster.members[0].pilot is not None
    )
    pilot = flight.roster.members[0].pilot
    assert pilot is not None
    was = pilot.player
    pilot.player = True
    try:
        yield Flown(campaign, flight, tmp_path_factory.mktemp("airfields"))
    finally:
        pilot.player = was
        settings.plugins = before
        LuaPluginManager.load_settings(settings)


def data(flown: Flown, key: str) -> list[Any]:
    table = flown.world.eval(f"RECKONING.data.{key}")
    return [] if table is None else list(table.values())


def test_airfields_of_players_have_a_frequency(flown: Flown) -> None:
    airport = flown.flight.departure.dcs_airport
    assert airport is not None
    fields = {f.airbase: f for f in data(flown, "airfields")}
    assert airport.name in fields
    assert all(f.side == 2 for f in fields.values())
    frequencies = [f.atis.frequency for f in fields.values()]
    assert len(set(frequencies)) == len(frequencies)
    assert all(118 <= f < 136 for f in frequencies)


def test_the_scripts_run(flown: Flown) -> None:
    assert script_errors(flown.world) == []
    assert flown.world.lines_with("Error in FSM handler") == []


def test_the_kneeboard_has_the_same_frequency(flown: Flown) -> None:
    (generator,) = flown.kneeboards
    airport = flown.flight.departure.dcs_airport
    assert airport is not None
    (field,) = [f for f in data(flown, "airfields") if f.airbase == airport.name]
    pages = [
        page
        for pages in generator.pages_by_airframe().values()
        for page in pages
        if isinstance(page, BriefingPage)
    ]
    assert pages
    row = pages[0].airfield_info_row("Departure", pages[0].flight.departure)
    assert any(f"ATIS {field.atis.frequency:.3f}".rstrip("0") in cell for cell in row)


def test_carriers_are_steered(flown: Flown) -> None:
    """Also those in the air defence network, as in the more detailed campaigns."""
    game, world = flown.game, flown.world
    assert len(world.eval("RECKONING.carriers.ships")) == len(data(flown, "carriers"))
    (generated,) = flown.reckoning
    names = {c.group_name for c in generated.mission_data.carriers}
    assert names
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(generated.air_defence, "group_names", lambda: iter(names))
        assert not names & set(generated._owners())
        patch.setitem(game.settings.plugins, "airboss", True)
        owned = names & set(generated._owners())
        assert owned == {
            c.group_name
            for c in generated.mission_data.carriers
            if airoperations.airboss_steers(game.settings, c)
        }


def test_carriers_know_their_lane(flown: Flown) -> None:
    game = flown.game
    fleets = {
        str(cp.id): cp
        for cp in game.theater.controlpoints
        if cp.is_carrier or cp.is_lha
    }
    ships = data(flown, "carriers")
    assert ships
    for ship in ships:
        base = fleets[ship.base]
        assert (ship.side == 2) == base.captured.is_blue
        assert ship.start.x == pytest.approx(base.position.x, abs=5000)
        times = [(w["from"], w.to) for _, w in sorted(ship.windows.items())]
        assert times == sorted(times)
        assert all(0 <= a < b for a, b in times)


def test_airboss_and_switched_off(flown: Flown) -> None:
    ship = SimpleNamespace(type="CVN_73")
    carrier = SimpleNamespace(
        blue=Player.BLUE, ship_group=SimpleNamespace(units=[ship])
    )
    steers = airoperations.airboss_steers

    def settings(**plugins: Any) -> Any:
        return SimpleNamespace(
            plugins={k.replace("_", "."): v for k, v in plugins.items()}
        )

    assert not steers(settings(airboss=False), cast(Any, carrier))
    assert steers(settings(airboss=True), cast(Any, carrier))
    ship.type = "KUZNECOW"
    assert not steers(settings(airboss=True), cast(Any, carrier))
    ship.type = "LHA_Tarawa"
    assert steers(settings(airboss=True), cast(Any, carrier))
    without = settings(airboss=True, airboss_enableForLHA=False)
    assert not steers(without, cast(Any, carrier))
    carrier.blue = Player.RED
    assert not steers(settings(airboss=True), cast(Any, carrier))


def test_windows_are_merged(flown: Flown) -> None:
    base = flown.flight.departure
    start = flown.game.conditions.start_time

    def flight(minutes: int, lands: bool) -> Any:
        plan = SimpleNamespace(
            takeoff_time=lambda: start + timedelta(minutes=minutes),
            landing_time=start + timedelta(minutes=minutes + 60),
        )
        return SimpleNamespace(
            departure=base, arrival=base if lands else None, flight_plan=plan
        )

    flights = [flight(5, False), flight(10, True), flight(-30, False)]
    assert _windows(base, iter(flights), start) == [
        {"from": 120, "to": 18 * 60},
        {"from": 60 * 60, "to": 85 * 60},
    ]
