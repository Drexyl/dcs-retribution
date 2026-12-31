"""How much a base should have, and how much it uses in a turn."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from typing import TYPE_CHECKING

from game.settings.logistics import LogisticsLevel
from game.theater.theatergroundobject import NavalGroundObject

from .arsenal import usual_stores, weapons_of
from .stock import Stock

if TYPE_CHECKING:
    from game.ato.flighttype import FlightType
    from game.squadrons import Squadron
    from game.theater import ControlPoint, Player, TheaterGroundObject

#: Turns that a base can go on for without new supplies.
TURNS_IN_STOCK = 3
#: How much more fits than there should be.
ROOM = 1.5

#: Tonnes of munitions for one sortie of an aeroplane or a helicopter, in general.
PLANE_MUNITIONS, HELICOPTER_MUNITIONS = 1.5, 0.4
#: The same for its missiles alone, where they aren't counted one by one.
AIR_TO_AIR_MUNITIONS = 0.4
#: Share of the aircraft that fly in a turn.
SORTIE_RATE = 0.7

#: Tonnes for each unit at the front, per turn.
FRONT_FUEL, FRONT_MUNITIONS = 0.2, 0.4
#: Tonnes for one missile of an air defence site.
MISSILE_WEIGHT = 0.6
#: Tonnes per turn that each air defence site is expected to use.
SITE_MUNITIONS = 1.0
#: What even an empty base has room for.
SMALLEST = Stock(fuel=10, munitions=10)


def sortie_fuel(squadron: Squadron) -> float:
    """Tonnes for one aircraft."""
    return float(squadron.aircraft.dcs_unit_type.fuel_max) / 1000


def munitions_for_attack(squadron: Squadron, task: FlightType | None = None) -> float:
    """Tonnes that one aircraft usually carries, for one mission or on average.

    Guided weapons that are counted one by one aren't part of it.
    """
    aircraft = squadron.aircraft
    least = HELICOPTER_MUNITIONS if aircraft.helicopter else PLANE_MUNITIONS
    if task is None:
        tasks = [
            t for t in squadron.auto_assignable_mission_types if t.is_air_to_ground
        ]
    else:
        tasks = [task]
    counted = squadron.coalition.game.settings.logistics is LogisticsLevel.FULL
    loads = [
        sum(
            store.weight
            for store in usual_stores(aircraft, t)
            if store.name is None or not counted
        )
        for t in tasks
    ]
    # Much more for bombers.
    return max(least, sum(loads) / len(loads) if loads else 0)


def front_line_use(cp: ControlPoint) -> Stock:
    if not cp.has_active_frontline:
        return Stock()
    # Not deployable_front_line_units, which depends on the supplies.
    units = min(
        cp.base.total_armor, cp.coalition.game.settings.perf_frontline_units_max_supply
    )
    return Stock(units * FRONT_FUEL, units * FRONT_MUNITIONS)


def uses_missiles_of_base(tgo: TheaterGroundObject) -> bool:
    """Ships have their missiles aboard."""
    return tgo.is_iads and not isinstance(tgo, NavalGroundObject)


def demand_of(cp: ControlPoint) -> Stock:
    """What the base uses in a busy turn."""
    demand = front_line_use(cp)
    weapons: Counter[str] = Counter()
    counted = cp.coalition.game.settings.logistics is LogisticsLevel.FULL
    for squadron in cp.coalition.air_wing.iter_squadrons():
        if squadron.arrival is not cp:
            continue
        # Including those that arrive at the end of this turn.
        aircraft = squadron.owned_aircraft + max(0, squadron.pending_deliveries)
        sorties = aircraft * SORTIE_RATE
        demand.fuel += sorties * sortie_fuel(squadron)
        demand.munitions += sorties * munitions_for_attack(squadron)
        if counted:
            weapons.update(weapons_of(squadron, SORTIE_RATE))
    demand.munitions += SITE_MUNITIONS * sum(
        1
        for tgo in cp.connected_objectives
        if uses_missiles_of_base(tgo) and not tgo.is_dead
    )
    demand.weapons = dict(weapons)
    return demand


def total(stocks: Iterable[Stock]) -> Stock:
    result = Stock()
    for stock in stocks:
        result = result + stock
    return result


def _share_alive(cp: ControlPoint, categories: tuple[str, ...]) -> float:
    """How much of some kind of building still stands. 1 if there never was one."""
    units = [
        unit
        for tgo in cp.connected_objectives
        if tgo.category in categories
        for unit in tgo.statics
    ]
    if not units:
        return 1.0
    return sum(unit.alive for unit in units) / len(units)


FUEL_DEPOTS = ("fuel",)
AMMO_DEPOTS = ("ammo", "ware", "warehouse")
FUEL_INDUSTRY = ("oil", "derrick", "fuel")
ARMS_INDUSTRY = ("factory", "ammo", "ware", "warehouse")


def capacity_of(cp: ControlPoint, target: Stock) -> Stock:
    """What fits. A base can keep some of it without its depots."""
    fuel = 0.4 + 0.6 * _share_alive(cp, FUEL_DEPOTS)
    ammo = 0.4 + 0.6 * _share_alive(cp, AMMO_DEPOTS)
    return Stock(
        max(SMALLEST.fuel, target.fuel * ROOM) * fuel,
        max(SMALLEST.munitions, target.munitions * ROOM) * ammo,
        {n: int(count * ROOM * ammo + 0.5) for n, count in target.weapons.items()},
    )


def industry_of(bases: Iterable[ControlPoint]) -> tuple[float, float]:
    """How much of a side's fuel and arms industry still works, from 0.3 to 1.

    The rest comes from outside the theater.
    """
    fuel: list[bool] = []
    arms: list[bool] = []
    for cp in bases:
        for tgo in cp.connected_objectives:
            for categories, found in (
                (FUEL_INDUSTRY, fuel),
                (ARMS_INDUSTRY, arms),
            ):
                if tgo.category in categories:
                    found.extend(unit.alive for unit in tgo.statics)

    def works(found: list[bool]) -> float:
        return 0.3 + 0.7 * (sum(found) / len(found) if found else 1.0)

    return works(fuel), works(arms)


def is_source(cp: ControlPoint) -> bool:
    """True if supplies are made here, or arrive from outside the theater."""
    return cp.is_offmap or cp.has_factory


def sources_of(player: Player, bases: list[ControlPoint]) -> list[ControlPoint]:
    """There is always one, or a side that lost its factories could never recover."""
    if sources := [cp for cp in bases if is_source(cp)]:
        return sources
    ashore = [cp for cp in bases if not cp.is_fleet]
    if not ashore:
        return []
    enemies = [
        cp
        for cp in ashore[0].coalition.game.theater.controlpoints
        if cp.captured is player.opponent
    ]

    def distance_to_enemy(cp: ControlPoint) -> float:
        return min((cp.distance_to(enemy) for enemy in enemies), default=0)

    return [max(ashore, key=distance_to_enemy)]
