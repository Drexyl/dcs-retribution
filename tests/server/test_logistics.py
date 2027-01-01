"""Fuel, munitions and guided weapons, in a real campaign."""

from __future__ import annotations

import copy
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock
from uuid import UUID
from zipfile import ZipFile

import pytest
from dcs import lua

from game import Game
from game.ato.flight import Flight
from game.ato.flighttype import FlightType
from game.ato.loadouts import Loadout
from game.data.weapons import Pylon, Weapon
from game.dcs.aircrafttype import AircraftType
from game.commands.errors import InvalidCommandError
from game.commands.flightediting import EditFlight, FlightChanges
from game.commands.planning import check_supplies_for
from game.logistics import arsenal, depot, needs
from game.logistics.arsenal import (
    split_name,
    store_for,
    weapons_in_stock_only,
)
from game.logistics.consumption import MissionConsumption
from game.logistics.depot import (
    Depot,
    base_level,
    flight_needs,
    loadout_from_stock,
    without_needs_of,
)
from game.logistics.effects import (
    front_line_factor,
    lose_stock,
    out_of_missiles,
    repairs_continue,
)
from game.logistics.needs import (
    capacity_of,
    demand_of,
    front_line_use,
    industry_of,
    munitions_for_attack,
    sources_of,
)
from game.logistics.stock import Stock
from game.logistics.supplychain import (
    CUT_OFF_SHARE,
    SupplyChain,
    SupplyDelivery,
    SupplyRoute,
)
from game.missiongenerator.aircraft.alertjets import assign_alert_jets
from game.plugins import LuaPluginManager
from game.reckoningresults import ReckoningResults
from game.server.auth import AccountId
from game.settings.logistics import LogisticsLevel
from game.sim import GameUpdateEvents
from game.sim.missionsimulation import MissionSimulation
from game.theater import ControlPoint, Player
from game.theater.transitnetwork import TransitConnection
from game.transfers import AirliftPlanner, SupplyOrder
from tests.missiongenerator.dcsworld import DcsWorld
from .conftest import Browsers
from .test_bases_and_sites import act, look
from .test_reckoning_mission import script_errors


def armed(flight: Any) -> Loadout:
    """An AMRAAM or whatever else fits. The tests have no loadout files."""
    return some_loadout(flight.unit_type)


def some_loadout(aircraft: Any) -> Loadout:
    pylons: dict[int, Weapon | None] = {}
    for pylon in Pylon.iter_pylons(aircraft):
        for weapon in sorted(pylon.allowed, key=lambda w: w.clsid):
            store = store_for(weapon)
            if store is not None and store.name is not None:
                pylons[pylon.number] = weapon
                break
        if len(pylons) == 2:
            break
    return Loadout("Test", pylons, None)


@pytest.fixture(scope="module")
def game(campaign: Game) -> Iterator[Game]:
    """The campaign after the first turn, with every weapon counted."""
    campaign.settings.logistics = LogisticsLevel.FULL
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(Loadout, "default_for", staticmethod(armed))
        patch.setattr(
            Loadout,
            "iter_for_aircraft",
            staticmethod(lambda aircraft: iter([some_loadout(aircraft)])),
        )
        arsenal._guided_weapons.cache_clear()
        events = GameUpdateEvents()
        campaign.finish_turn(events)
        campaign.initialize_turn(events)
        yield campaign
    arsenal._guided_weapons.cache_clear()


@pytest.fixture(autouse=True)
def restored_stock(game: Game) -> Iterator[None]:
    settings = copy.copy(game.settings.__dict__)
    bases = {
        cp: (copy.deepcopy(cp.base.stock), copy.deepcopy(cp.base.stock_target))
        for cp in game.theater.controlpoints
    }
    turn = game.turn
    before = {c: list(c.transfers) for c in (game.blue, game.red)}
    yield
    game.turn = turn
    for coalition, transfers in before.items():
        for transfer in list(coalition.transfers):
            if transfer not in transfers:
                coalition.transfers.cancel_transfer(transfer)
    game.settings.__dict__.update(settings)
    for cp, (stock, target) in bases.items():
        cp.base.stock, cp.base.stock_target = stock, target


def stock_of(cp: ControlPoint) -> Stock:
    assert cp.base.stock is not None
    return cp.base.stock


def target_of(cp: ControlPoint) -> Stock:
    assert cp.base.stock_target is not None
    return cp.base.stock_target


def a_flight(game: Game, side: Player = Player.BLUE) -> Flight:
    """One that a base ashore sends out armed."""
    for package in game.coalition_for(side).ato.packages:
        for flight in package.flights:
            needs = flight_needs(flight, stock_of(flight.departure).weapons)
            if not flight.departure.is_fleet and needs.weapons and needs.fuel:
                return flight
    raise AssertionError("No flight is armed")


def link(game: Game) -> tuple[ControlPoint, ControlPoint]:
    """A source and a base that it can send supplies to by road."""
    for source in sources_of(Player.BLUE, list(game.theater.player_points())):
        for cp in source.convoy_routes:
            if cp.captured.is_blue and not cp.is_fleet:
                return source, cp
    raise AssertionError("The campaign has no road from a source")


def consumer(game: Game) -> ControlPoint:
    """A base ashore that depends on others."""
    sources = sources_of(Player.BLUE, list(game.theater.player_points()))
    return next(
        cp
        for cp in game.theater.player_points()
        if cp not in sources and cp.has_active_frontline
    )


# Names ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "group, expected",
    [
        ("AIM-120C", ("AIM-120C", 1)),
        ("2xGBU-12", ("GBU-12", 2)),
        ("AGM-114K * 4", ("AGM-114K", 4)),
        ("2 x ALARM", ("ALARM", 2)),
        ("LD-10 x 2", ("LD-10", 2)),
    ],
)
def test_names_of_weapons(group: str, expected: tuple[str, int]) -> None:
    assert split_name(group) == expected


def test_every_weapon_can_be_counted() -> None:
    for group in arsenal.WeaponGroup.every():
        for weapon in group.weapons:
            store = store_for(weapon)
            if store is not None:
                assert store.count >= 1, weapon.name
                pallet = weapon.name.startswith("Ammo ")
                # A bay of the B-2 holds 40 small bombs.
                assert store.name is None or pallet or store.count <= 40, weapon.name
                assert store.weight >= 0


# Stock ----------------------------------------------------------------------------


def test_stock_never_gives_more_than_it_has() -> None:
    stock = Stock(10, 5, {"AIM-9M": 3})
    taken = stock.remove(Stock(4, 8, {"AIM-9M": 5, "AIM-120C": 2}))
    assert taken == Stock(4, 5, {"AIM-9M": 3, "AIM-120C": 0})
    assert (stock.fuel, stock.munitions, stock.weapons["AIM-9M"]) == (6, 0, 0)


def test_a_part_of_a_mixed_load_is_whole_weapons() -> None:
    load = Stock(8, 4, {"AIM-120C": 2, "AIM-9M": 2})
    part = load.part(0.25)
    assert (part.fuel, part.munitions, sum(part.weapons.values())) == (2, 1, 1)
    assert load.part(1) == load
    assert sum(load.part(0).weapons.values()) == 0


def test_what_did_not_arrive_is_not_counted() -> None:
    stock = Stock()
    stock.add(Stock(weapons={"AIM-9M": 0, "GBU-12": 2}))
    assert stock.weapons == {"GBU-12": 2}


def test_a_new_campaign_starts_supplied(game: Game) -> None:
    for coalition in (game.blue, game.red):
        for cp in game.theater.control_points_for(coalition.player):
            level = base_level(cp)
            assert level is not None and level.lowest >= 0.9, cp.name
    flight = a_flight(game)
    assert Depot(flight.departure).planned.fuel > 0


def test_nothing_happens_while_it_is_off(game: Game) -> None:
    game.settings.logistics = LogisticsLevel.OFF
    flight = a_flight(game)
    stock_of(flight.departure).fuel = 0
    assert Depot(flight.departure).missing_for(Stock(1000)) is None
    assert flight.squadron.can_be_fuelled(100)
    assert front_line_factor(flight.departure) == 1
    before = copy.deepcopy(stock_of(flight.departure))
    SupplyChain(game.blue).end_turn(game.conditions.start_time, GameUpdateEvents())
    assert stock_of(flight.departure) == before


# What it means to run short -------------------------------------------------------


def test_no_fuel_no_flights(game: Game) -> None:
    squadron = a_flight(game).squadron
    stock_of(squadron.location).fuel = 0
    assert not squadron.can_be_fuelled(1)
    assert not squadron.can_fulfill_flight(1)


def test_other_weapons_replace_those_that_ran_out(game: Game) -> None:
    flight = a_flight(game)
    loadout = flight.roster.members[0].loadout
    stock = stock_of(flight.departure)
    assert loadout_from_stock(flight, loadout) is loadout or stock.weapons
    for name in stock.weapons:
        stock.weapons[name] = 0
    replaced = loadout_from_stock(flight, loadout)
    assert not arsenal.armament(
        list(arsenal.stores_on(replaced)), stock.weapons
    ).weapons


def test_only_as_many_as_there_are() -> None:
    hornet = AircraftType.named("F/A-18C Hornet (Lot 20)")
    loadout = some_loadout(hornet)
    names = [s.name for s in arsenal.stores_on(loadout) if s.name]
    counts = arsenal.armament(list(arsenal.stores_on(loadout)), set(names)).weapons
    assert weapons_in_stock_only(loadout, hornet, dict(counts), 1) is loadout
    fewer = weapons_in_stock_only(loadout, hornet, dict(counts), 2)
    assert fewer is not loadout
    left = arsenal.armament(list(arsenal.stores_on(fewer)), set(names)).weapons
    assert all(2 * n <= counts[name] for name, n in left.items())


def test_shortages_at_the_front(game: Game) -> None:
    cp = next(cp for cp in game.theater.player_points() if cp.has_active_frontline)
    full = cp.frontline_unit_count_limit
    stock_of(cp).munitions = 0
    assert cp.frontline_unit_count_limit == round(full * 0.4)
    assert out_of_missiles(cp)
    stock_of(cp).fuel = 0
    game.turn = 3
    assert not repairs_continue(cp)
    game.turn = 4
    assert repairs_continue(cp)


def test_replacements_exist_on_the_date_of_the_campaign(
    game: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    flight = a_flight(game)
    loadout = flight.roster.members[0].loadout
    older = some_loadout(flight.unit_type)
    monkeypatch.setattr(Loadout, "degrade_for_date", lambda *args: older)
    game.settings.restrict_weapons_by_date = True
    stock = stock_of(flight.departure)
    stock.weapons = {n: 1000 for n in stock.weapons}
    assert loadout_from_stock(flight, loadout) is loadout
    stock.weapons = {n: 0 for n in stock.weapons}
    replaced = loadout_from_stock(flight, loadout)
    assert replaced is not loadout and replaced is not older
    stores = list(arsenal.stores_on(replaced))
    assert not arsenal.armament(stores, stock.weapons).weapons


def test_a_captured_base_loses_half(game: Game) -> None:
    cp = a_flight(game).departure
    fuel = stock_of(cp).fuel
    lose_stock(cp)
    assert stock_of(cp).fuel == fuel / 2
    assert stock_of(cp).weapons == {}


# Shipments ------------------------------------------------------------------------


def test_supplies_travel_by_convoy(game: Game) -> None:
    source, cp = link(game)
    now, events = game.conditions.start_time, GameUpdateEvents()
    before, there = stock_of(source).fuel, stock_of(cp).fuel
    order = SupplyChain(game.blue).send(source, cp, Stock(100), now, events)
    assert stock_of(source).fuel == before - 100
    assert order.size == 4 and order.transport is not None
    assert SupplyChain(game.blue).on_the_way(cp).fuel == 100
    # The lorries aren't troops.
    unit = next(iter(order.units))
    allocated = cp.allocated_ground_units(game.blue.transfers)
    assert unit not in allocated.transferring
    order.kill_unit(unit)
    assert order.cargo.fuel == 75
    order.disband_at(cp)
    assert stock_of(cp).fuel == there + 75
    assert unit not in cp.base.armor


def test_a_cancelled_shipment_returns(game: Game) -> None:
    source, cp = link(game)
    before = copy.deepcopy(stock_of(source))
    order = SupplyChain(game.blue).send(
        source,
        cp,
        Stock(60, 30, {"AIM-9M": 5}),
        game.conditions.start_time,
        GameUpdateEvents(),
    )
    game.blue.transfers.cancel_transfer(order)
    after = stock_of(source)
    assert after.fuel == pytest.approx(before.fuel)
    assert after.munitions == pytest.approx(before.munitions)


def test_shipments_split_with_their_cargo(game: Game) -> None:
    source, cp = link(game)
    order = SupplyChain(game.blue).send(
        source, cp, Stock(200), game.conditions.start_time, GameUpdateEvents()
    )
    size = order.size
    part = game.blue.transfers.split_transfer(order, 2)
    assert isinstance(part, SupplyOrder)
    assert (part.size, order.size) == (2, size - 2)
    assert part.cargo.fuel == pytest.approx(200 * 2 / size)
    assert part.cargo.fuel + order.cargo.fuel == pytest.approx(200)


def test_short_bases_are_supplied_automatically(game: Game) -> None:
    game.turn = 3
    cp = consumer(game)
    stock_of(cp).fuel = stock_of(cp).munitions = 0
    chain = SupplyChain(game.blue)
    chain.end_turn(game.conditions.start_time, GameUpdateEvents())
    coming = chain.on_the_way(cp)
    assert coming.munitions > 0
    # Nothing more is sent for the same shortage.
    count = len(list(game.blue.transfers))
    stock_of(cp).fuel = stock_of(cp).munitions = 0
    chain._ship(game.conditions.start_time, GameUpdateEvents())
    assert len(list(game.blue.transfers)) == count


def test_no_base_runs_dry_without_losses(game: Game) -> None:
    """Every base uses what its flights may need, turn after turn."""
    game.turn = 3
    now, events = game.conditions.start_time, GameUpdateEvents()
    for coalition in (game.blue, game.red):
        for _ in range(10):
            for cp in game.theater.control_points_for(coalition.player):
                rest = (demand_of(cp) - front_line_use(cp)).at_least_zero()
                stock_of(cp).remove(rest)
            coalition.transfers.perform_transfers(events)
            SupplyChain(coalition).end_turn(now, events)
            coalition.transfers.plan_transports(now, events)
        chain = SupplyChain(coalition)
        for cp in game.theater.control_points_for(coalition.player):
            if chain._suppliers.get(cp) or chain.is_source(cp):
                level = base_level(cp)
                assert level is not None
                assert min(level.fuel, level.munitions) > 0.5, cp.name


def test_sources_make_what_the_bases_around_them_need(game: Game) -> None:
    chain = SupplyChain(game.blue)
    demands = {cp: demand_of(cp) for cp in game.theater.player_points()}
    served = chain._demand_by_source(demands)
    ashore = sum(d.fuel for cp, d in demands.items() if not cp.is_fleet)
    assert sum(d.fuel for d in served.values()) == pytest.approx(ashore)
    for source, demand in served.items():
        assert demand.fuel >= demands[source].fuel


def test_a_side_with_sources_off_the_map_only(
    game: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    ashore = consumer(game)
    away: Any = Mock(is_offmap=True, is_fleet=False)
    monkeypatch.setattr("game.logistics.needs.is_source", lambda cp: cp is away)
    monkeypatch.setattr(SupplyChain, "bases", [away, ashore])
    chain = SupplyChain(game.blue)
    assert chain._sources == [away, ashore]
    assert not chain._cut_off_sources
    chain = SupplyChain(game.blue)
    chain._reached[away] = {ashore: SupplyRoute(away, 1.0, 1, by_air=False)}
    assert chain._sources == [away]


def test_a_base_that_nothing_reaches_goes_on(
    game: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(SupplyChain, "_find_reach", lambda *args: {})
    chain = SupplyChain(game.blue)
    ashore = [cp for cp in chain.bases if not (cp.is_fleet or cp.is_offmap)]
    assert set(ashore) <= set(chain._sources)
    cut_off = chain._cut_off_sources
    assert cut_off and not any(cp.has_factory for cp in cut_off)
    demand = demand_of(cut_off[0])
    cut_off[0].base.stock = Stock()
    chain._produce()
    assert stock_of(cut_off[0]).fuel == pytest.approx(
        demand.fuel * CUT_OFF_SHARE * industry_of(chain.bases)[0]
    )


def test_air_links_need_an_aircraft_that_can_fly_them(
    game: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, cp = link(game)
    network = game.blue.transit_network
    monkeypatch.setattr(network, "link_type", lambda a, b: TransitConnection.Airlift)
    monkeypatch.setattr(SupplyChain, "_transports", [])
    assert cp not in SupplyChain(game.blue)._reach(source)
    lift = SimpleNamespace(aircraft="Mi-8", location=source)
    monkeypatch.setattr(SupplyChain, "_transports", [lift])
    monkeypatch.setattr(AirliftPlanner, "can_airlift", lambda *args: True)
    assert SupplyChain(game.blue)._reach(source)[cp].by_air
    # A few aircraft can't bring everything.
    assert SupplyChain(game.blue)._cut_off_sources


def test_no_more_is_sent_than_aircraft_can_carry(
    game: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, cp = link(game)
    route = SupplyRoute(source, 1.0, 1, by_air=True)
    monkeypatch.setattr(SupplyChain, "_suppliers", {cp: [route]})
    for room, sent in ((0, 0), (3, 1)):
        stock_of(cp).fuel = 0
        monkeypatch.setattr(SupplyChain, "_room_on_aircraft", room)
        before = len(list(game.blue.transfers))
        SupplyChain(game.blue)._ship(game.conditions.start_time, GameUpdateEvents())
        assert len(list(game.blue.transfers)) == before + sent


def test_distant_bases_start_with_more(
    game: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, cp = link(game)
    route = SupplyRoute(source, 1.0, 9, by_air=False)
    monkeypatch.setattr(SupplyChain, "_sources", [source])
    monkeypatch.setattr(SupplyChain, "_suppliers", {cp: [route]})
    monkeypatch.setattr(game, "turn", 1)
    cp.base.stock = None
    SupplyChain(game.blue).prepare()
    assert target_of(cp).fuel == pytest.approx(demand_of(cp).fuel * 3)
    assert stock_of(cp).fuel == pytest.approx(demand_of(cp).fuel * 11)


def test_parked_aircraft_carry_nothing(game: Game) -> None:
    flight = a_flight(game)
    before = list(game.blue.ato.packages)
    try:
        game.blue.ato.packages.clear()
        names = [f"unit {i}" for i in range(flight.count)]
        for reckoning in (None, module([])):
            consumption = MissionConsumption(game, debriefing(flight, names, reckoning))
            consumption._add_flight(flight, names)
            assert not consumption.use
    finally:
        game.blue.ato.packages[:] = before


def test_no_munitions_no_attacks(game: Game) -> None:
    flight = a_flight(game)
    squadron = flight.squadron
    stock_of(squadron.location).munitions = 0
    assert not squadron.can_be_armed(FlightType.STRIKE, 1)
    assert squadron.can_be_armed(FlightType.RECON, 1)
    stock_of(squadron.location).munitions = 1000
    assert squadron.can_be_armed(FlightType.STRIKE, 1)


def test_no_weapons_no_missions(game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
    squadron = a_flight(game).squadron
    missile = next(
        weapon
        for pylon in Pylon.iter_pylons(squadron.aircraft)
        for weapon in sorted(pylon.allowed, key=lambda w: w.clsid)
        if (store := store_for(weapon)) and store.kind is arsenal.Kind.AIR_TO_AIR
    )
    pylon = next(
        p for p in Pylon.iter_pylons(squadron.aircraft) if missile in p.allowed
    )
    loadout = Loadout("Test", {pylon.number: missile}, None)
    monkeypatch.setattr(
        Loadout, "default_for_task_and_aircraft", staticmethod(lambda *_: loadout)
    )
    game.settings.restrict_weapons_by_date = False
    store = store_for(missile)
    assert store is not None and store.name is not None
    stock = stock_of(squadron.location)
    stock.weapons = {store.name: 1000}
    assert squadron.can_be_armed(FlightType.BARCAP, 1)
    stock.weapons = {store.name: 0}
    assert not squadron.can_be_armed(FlightType.BARCAP, 1)
    assert squadron.can_be_armed(FlightType.RECON, 1)


@pytest.mark.parametrize("exists", [True, False])
def test_the_date_is_not_a_shortage(
    game: Game, monkeypatch: pytest.MonkeyPatch, exists: bool
) -> None:
    flight = a_flight(game)
    older = arsenal.Store("Old", 1, 0.1, arsenal.Kind.AIR_TO_AIR)
    dated, empty = Loadout("Dated", {}, None), Loadout("Empty", {}, None)
    on_it = {"Dated": [older] if exists else [], "Empty": []}
    monkeypatch.setattr(depot, "dated_loadout", lambda *_: dated)
    monkeypatch.setattr(depot, "stores_on", lambda loadout: on_it[loadout.name])
    monkeypatch.setattr(depot, "weapons_in_stock_only", lambda *_: empty)
    monkeypatch.setattr(depot, "stores_carried", lambda *_: ())
    monkeypatch.setattr(flight, "flight_type", FlightType.BARCAP)
    stock_of(flight.departure).weapons = {"Old": 0}
    # Out of the older missile is a shortage. That there never was any isn't.
    armed = flight.squadron.can_be_armed(FlightType.BARCAP, 1)
    assert armed is not exists
    assert Depot(flight.departure).left_unarmed(flight) is exists


def test_bombers_need_more(game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
    bombs = (arsenal.Store(None, 84, 19.0, arsenal.Kind.OTHER),)
    monkeypatch.setattr(needs, "usual_stores", lambda *_: bombs)
    squadron = a_flight(game).squadron
    assert munitions_for_attack(squadron, FlightType.STRIKE) == 19
    monkeypatch.setattr(needs, "usual_stores", lambda *_: ())
    assert munitions_for_attack(squadron, FlightType.STRIKE) <= 1.5


def test_near_convoys_come_before_nearer_aircraft(
    game: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, cp = link(game)
    other = next(b for b in game.blue.air_wing.iter_squadrons()).location
    reach = {
        source: {cp: SupplyRoute(source, 9.0, 2, by_air=False)},
        other: {cp: SupplyRoute(other, 1.0, 1, by_air=True)},
    }
    chain = SupplyChain(game.blue)
    monkeypatch.setattr(SupplyChain, "_sources", list(reach))
    monkeypatch.setattr(chain, "_reach", reach.__getitem__)
    assert [r.by_air for r in chain._suppliers[cp]] == [False, True]


def test_convoys_under_way_need_no_aircraft(game: Game) -> None:
    source, cp = link(game)
    now, events = game.conditions.start_time, GameUpdateEvents()
    chain = SupplyChain(game.blue)
    room = chain._room_on_aircraft
    order = chain.send(source, cp, Stock(fuel=50), now, events)
    transport, order.transport = order.transport, None
    assert chain._room_on_aircraft == room
    order.request_airflift = True
    assert chain._room_on_aircraft == room - order.size
    order.transport, order.request_airflift = transport, False


def test_pieces_of_an_airlift_all_count(
    game: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, cp = link(game)
    routes = [SupplyRoute(source, 1.0, 1, by_air=True)] * 2
    monkeypatch.setattr(SupplyChain, "_suppliers", {cp: routes})
    monkeypatch.setattr(SupplyChain, "_room_on_aircraft", 100)
    ordered: list[float] = []

    def take_in_pieces(order: SupplyOrder, *_: Any) -> None:
        ordered.append(order.cargo.weight)
        # Like an order that aircraft took most of.
        order.cargo = Stock()
        order.units.clear()

    monkeypatch.setattr(game.blue.transfers, "new_transfer", take_in_pieces)
    stock_of(source).fuel = 10000
    stock_of(cp).fuel = 0
    SupplyChain(game.blue)._ship(game.conditions.start_time, GameUpdateEvents())
    # The first order was all that the base needs, however it travels.
    assert len([w for w in ordered if w]) == 1


def test_starting_over_makes_no_supplies(game: Game) -> None:
    source, cp = link(game)
    game.turn = 1
    before = sum(stock_of(b).fuel for b in (source, cp))
    now, events = game.conditions.start_time, GameUpdateEvents()
    SupplyChain(game.blue).send(source, cp, Stock(fuel=30), now, events)
    SupplyChain(game.blue).prepare()
    after = sum(stock_of(b).fuel for b in (source, cp)) + 30
    assert after == pytest.approx(before)


def test_people_can_send_everything_themselves(game: Game) -> None:
    game.turn = 3
    game.settings.automate_supplies = False
    cp = consumer(game)
    stock_of(cp).munitions = 0
    chain = SupplyChain(game.blue)
    chain.end_turn(game.conditions.start_time, GameUpdateEvents())
    assert chain.on_the_way(cp).is_empty


def test_destroyed_depots_hold_less(game: Game) -> None:
    for cp in game.theater.controlpoints:
        units = [
            u
            for t in cp.connected_objectives
            if t.category == "ammo"
            for u in t.statics
        ]
        if not units or cp.captured.is_neutral:
            continue
        before = capacity_of(cp, target_of(cp)).munitions
        alive = [u.alive for u in units]
        try:
            for u in units:
                u.alive = False
            assert capacity_of(cp, target_of(cp)).munitions < before
        finally:
            for u, was in zip(units, alive):
                u.alive = was
        return
    raise AssertionError("The campaign has no ammo depots")


def test_there_is_always_a_source(game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("game.logistics.needs.is_source", lambda cp: False)
    for player in (Player.BLUE, Player.RED):
        bases = list(game.theater.control_points_for(player))
        assert len(sources_of(player, bases)) == 1


# Missions -------------------------------------------------------------------------


def debriefing(
    flight: Flight, lost: list[str], reckoning: dict[str, Any] | None
) -> Any:
    names = [f"unit {i}" for i in range(flight.count)]
    return SimpleNamespace(
        unit_map=SimpleNamespace(
            aircraft={n: SimpleNamespace(flight=flight) for n in names}
        ),
        state_data=SimpleNamespace(
            killed_aircraft=lost, reckoning=ReckoningResults.from_json(reckoning)
        ),
    )


def spent(game: Game, flight: Flight, report: Any) -> Stock:
    """What only this flight took from its base."""
    ato = flight.coalition.ato
    packages, others = ato.packages, game.red.ato.packages
    try:
        ato.packages = [flight.package]
        flights = flight.package.flights
        flight.package.flights = [flight]
        if flight.coalition is game.blue:
            game.red.ato.packages = []
        before = copy.deepcopy(stock_of(flight.departure))
        MissionConsumption(game, report).commit()
        return before - stock_of(flight.departure)
    finally:
        flight.package.flights = flights
        ato.packages = packages
        game.red.ato.packages = others


def module(sorties: list[Any], **more: Any) -> dict[str, Any]:
    return {
        "version": 1,
        "modules": [{"name": "supply", "state": "running", "errors": 0}],
        "sorties": sorties,
        **more,
    }


def test_lost_aircraft_lose_everything(game: Game) -> None:
    flight = a_flight(game)
    needs = flight_needs(flight, stock_of(flight.departure).weapons)
    names = [f"unit {i}" for i in range(flight.count)]
    used = spent(game, flight, debriefing(flight, names, module([])))
    assert used.fuel == pytest.approx(needs.fuel)
    assert {n: c for n, c in used.weapons.items() if c} == {
        n: c for n, c in needs.weapons.items() if c
    }


def test_only_what_was_reported_is_used(game: Game) -> None:
    flight = a_flight(game)
    kilograms = flight.fuel / 2
    report = module([{"unit": "unit 0", "fuel": kilograms, "fired": []}])
    used = spent(game, flight, debriefing(flight, [], report))
    assert used.fuel == pytest.approx(kilograms / 1000)
    assert not any(used.weapons.values())


def test_use_is_estimated_without_the_script(game: Game) -> None:
    flight = a_flight(game)
    needs = flight_needs(flight, stock_of(flight.departure).weapons)
    used = spent(game, flight, debriefing(flight, [], None))
    assert used.fuel == pytest.approx(needs.fuel * 0.8)


def test_players_move_supplies(game: Game) -> None:
    source, cp = link(game)
    before, there = stock_of(source).fuel, stock_of(cp).fuel
    run = {
        "origin": str(source.id),
        "destination": str(cp.id),
        "kind": "fuel",
        "tonnes": 20,
    }
    flight = a_flight(game)
    report = module([], supply_runs=[run, {**run, "destination": str(UUID(int=5))}])
    spent(game, flight, debriefing(flight, [], report))
    assert stock_of(source).fuel == pytest.approx(before - 20)
    assert stock_of(cp).fuel == pytest.approx(there + 20)


def test_what_was_burnt_cannot_be_carried_away(game: Game) -> None:
    flight = a_flight(game)
    source = flight.departure
    cp = next(c for c in game.theater.player_points() if c is not source)
    needs = flight_needs(flight, stock_of(source).weapons)
    stock_of(source).fuel = needs.fuel + 5
    there = stock_of(cp).fuel
    names = [f"unit {i}" for i in range(flight.count)]
    run = {
        "origin": str(source.id),
        "destination": str(cp.id),
        "kind": "fuel",
        "tonnes": 20,
    }
    spent(game, flight, debriefing(flight, names, module([], supply_runs=[run])))
    assert stock_of(cp).fuel == pytest.approx(there + 5)


def test_weapons_arrive_where_they_are_needed(game: Game) -> None:
    source, cp = link(game)
    name = next(n for n, c in target_of(source).weapons.items() if c)
    stock_of(source).weapons = {name: 4}
    target_of(cp).weapons = {name: 100}
    stock_of(cp).weapons = {name: 1}
    SupplyChain(game.blue).deliver(SupplyDelivery(source, cp, "weapons", 100))
    assert stock_of(cp).weapons[name] == 5
    assert stock_of(source).weapons[name] == 0


def test_a_mission_with_logistics(game: Game, tmp_path: Path) -> None:
    settings = game.settings
    LuaPluginManager.load_settings(settings)
    settings.plugins = {**settings.plugins, "reckoning": True}
    flight = a_flight(game)
    empty = next(cp for cp in game.theater.enemy_points() if not cp.is_fleet)
    stock_of(empty).munitions = 0
    simulation = MissionSimulation(game)
    simulation.begin_simulation()
    simulation.generate_miz(tmp_path / "mission.miz")
    with ZipFile(tmp_path / "mission.miz") as miz:
        warehouses = lua.loads(miz.read("warehouses").decode())["warehouses"]
    airport = flight.departure.dcs_airport
    assert airport is not None
    limited = warehouses["airports"][airport.id]
    assert limited["unlimitedFuel"] is False
    needed = Depot(flight.departure).planned.fuel
    assert limited["jet_fuel"]["InitFuel"] > needed
    assert limited["gasoline"]["InitFuel"] == limited["jet_fuel"]["InitFuel"]

    world = DcsWorld(tmp_path / "mission.miz", tmp_path)
    world.advance(60)
    assert script_errors(world) == []
    assert world.eval("RECKONING.modules.supply.state") == "running"
    base = f"RECKONING.data.supply.bases['{flight.departure.id}']"
    assert world.eval(f"{base}.fuel") == pytest.approx(
        stock_of(flight.departure).fuel, rel=0.01
    )
    report = simulation.debrief_current_state(tmp_path / "state.json")
    assert report is not None
    assert "supply" in report.state_data.reckoning.working_modules
    # Somebody has taken off by now, and the campaign takes it from the stock.
    assert report.state_data.reckoning.sorties
    before = {cp: stock_of(cp).fuel for cp in game.theater.player_points()}
    MissionConsumption(game, report).commit()
    for cp, fuel in before.items():
        assert 0 <= stock_of(cp).fuel <= fuel


# Screens --------------------------------------------------------------------------


def test_sending_supplies_from_the_window(game: Game, browsers: Browsers) -> None:
    source, cp = link(game)
    blue = browsers.signed_in(AccountId.BLUE_COMMANDER)
    window = look(blue, source)
    fuel = window["supplies"]["items"][0]
    assert fuel["id"] == "fuel"
    assert fuel["stock"] == pytest.approx(stock_of(source).fuel)
    ids = [d["id"] for d in window["management"]["supply_destinations"]]
    assert str(cp.id) in ids

    response = act(
        blue, source, "POST", "/supplies", destination_id=str(cp.id), fuel=50
    )
    assert response.status_code == 204, response.text
    assert SupplyChain(game.blue).on_the_way(cp).fuel == 50
    listed = blue.get("/api/transfers/?side=Blue").json()
    assert any(t["cargo"] == "50 t fuel" for t in listed)

    for body in ({"fuel": 1_000_000}, {"fuel": -5}, {}, {"weapons": {"Nuke": 1}}):
        response = act(
            blue, source, "POST", "/supplies", destination_id=str(cp.id), **body
        )
        assert response.status_code == 400, body


def test_planned_flights_keep_their_supplies(game: Game, browsers: Browsers) -> None:
    flight = a_flight(game)
    base = flight.departure
    blue = browsers.signed_in(AccountId.BLUE_COMMANDER)
    destination = look(blue, base)["management"]["supply_destinations"][0]["id"]
    stock_of(base).fuel = Depot(base).planned.fuel + 10
    refused = act(blue, base, "POST", "/supplies", destination_id=destination, fuel=15)
    assert refused.status_code == 400
    assert "Planned flights need" in refused.text
    accepted = act(blue, base, "POST", "/supplies", destination_id=destination, fuel=10)
    assert accepted.status_code == 204, accepted.text


def test_the_enemy_learns_nothing_from_the_front(
    game: Game, browsers: Browsers
) -> None:
    cp = next(cp for cp in game.theater.player_points() if cp.has_active_frontline)
    red = browsers.signed_in(AccountId.RED_COMMANDER)
    before = look(red, cp)
    stock_of(cp).munitions = 0
    assert look(red, cp) == before
    blue = browsers.signed_in(AccountId.BLUE_COMMANDER)
    assert "supplies are short" in look(blue, cp)["details"]["deployable_reason"]


def test_clones_and_changes_need_supplies(game: Game) -> None:
    flight = a_flight(game)
    stock_of(flight.departure).fuel = Depot(flight.departure).planned.fuel
    with pytest.raises(InvalidCommandError, match="fuel"):
        check_supplies_for([flight])
    # One aircraft fewer with more fuel each is still the same amount.
    most = flight.unit_type.dcs_unit_type.fuel_max
    assert flight.count > 1
    fuel = min(most, flight.fuel)
    edit = EditFlight(flight, FlightChanges(count=flight.count + 1, fuel_kg=fuel))
    with pytest.raises(InvalidCommandError, match="fuel"):
        edit._check_supplies()
    less = fuel * flight.count / (flight.count + 1)
    stock_of(flight.departure).weapons = {}
    stock_of(flight.departure).munitions = 1000
    EditFlight(
        flight, FlightChanges(count=flight.count + 1, fuel_kg=less - 1)
    )._check_supplies()


def test_a_flight_can_be_replaced_at_a_short_base(game: Game) -> None:
    flight = a_flight(game)
    stock_of(flight.departure).fuel = Depot(flight.departure).planned.fuel
    assert not flight.squadron.can_be_fuelled(flight.count)
    with without_needs_of(flight):
        assert flight.squadron.can_be_fuelled(flight.count)
    assert not flight.squadron.can_be_fuelled(flight.count)


def test_no_alert_without_fuel(game: Game) -> None:
    settings = game.settings
    settings.plugins = {
        **settings.plugins,
        "reckoning": True,
        "reckoning.blueAlert": True,
        "reckoning.redGci": True,
    }
    base = next(b for b in game.theater.controlpoints if assign_alert_jets(settings, b))
    stock_of(base).fuel = Depot(base).planned.fuel
    assert assign_alert_jets(settings, base) == {}


def test_enemy_stock_is_hidden(game: Game, browsers: Browsers) -> None:
    red = browsers.signed_in(AccountId.RED_COMMANDER)
    source, _ = link(game)
    assert look(red, source)["supplies"] is None


def test_a_flight_shows_and_respects_the_stock(game: Game, browsers: Browsers) -> None:
    blue = browsers.signed_in(AccountId.BLUE_COMMANDER)
    flight = a_flight(game)
    shown = blue.get(f"/api/planning/flights/{flight.id}").json()["supplies"]
    assert shown["base"] == flight.departure.name
    assert shown["fuel_needed"] > 0
    name = shown["weapons"][0]["name"]
    assert shown["weapons"][0]["needed"] > 0
    number = next(
        n
        for n, w in flight.roster.members[0].loadout.pylons.items()
        if w is not None and (s := store_for(w)) is not None and s.name == name
    )
    weapon = flight.roster.members[0].loadout.pylons[number]
    assert weapon is not None
    stock_of(flight.departure).weapons[name] = 0
    path = f"/api/planning/flights/{flight.id}"

    def carry(clsid: str | None) -> Any:
        revision = blue.get(path).json()["revision"]
        return blue.patch(
            f"{path}/members/0",
            json={"pylons": {str(number): clsid}},
            headers={"If-Match": revision},
        )

    # It may be taken off, but there is none left to put back.
    assert carry(None).status_code == 204
    refused = carry(weapon.clsid)
    assert refused.status_code == 400
    assert f"0 x {name}" in refused.text
