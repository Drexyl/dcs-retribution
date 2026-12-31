"""What is left at a base once its planned flights are fuelled and armed."""

from __future__ import annotations

from collections.abc import Collection, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cached_property
from typing import Optional, TYPE_CHECKING

from game.settings.logistics import LogisticsLevel

from .arsenal import (
    armament,
    dated_loadout,
    is_for,
    stores_carried,
    stores_on,
    weapons_in_stock_only,
)
from .needs import AIR_TO_AIR_MUNITIONS, munitions_for_attack, sortie_fuel, total
from .stock import NEGLIGIBLE, Stock

if TYPE_CHECKING:
    from game import Game
    from game.ato.flight import Flight
    from game.ato.flighttype import FlightType
    from game.ato.loadouts import Loadout
    from game.squadrons import Squadron
    from game.theater import ControlPoint

#: Below this share of what it should have, a base is short of something.
SHORT = 0.35
#: Below this share its missile sites hold fire and its troops hold back.
CRITICAL = 0.05


def supplies_enabled(game: Game) -> bool:
    return game.settings.logistics is not LogisticsLevel.OFF


def _is_supplied(cp: ControlPoint) -> bool:
    return (
        not cp.captured.is_neutral
        and supplies_enabled(cp.coalition.game)
        and cp.base.stock is not None
    )


@dataclass(frozen=True)
class BaseLevel:
    """How full the depots of a base are, as a share of what it should have."""

    fuel: float
    munitions: float

    @property
    def lowest(self) -> float:
        return min(self.fuel, self.munitions)


def base_level(cp: ControlPoint) -> Optional[BaseLevel]:
    """None if the base never runs out."""
    if not _is_supplied(cp):
        return None
    stock, target = cp.base.stock, cp.base.stock_target
    assert stock is not None
    if target is None:
        return None

    def share(present: float, needed: float) -> float:
        # A base that needs nothing isn't short of it.
        return present / needed if needed >= 1 else 1.0

    return BaseLevel(
        fuel=share(stock.fuel, target.fuel),
        munitions=share(stock.munitions, target.munitions),
    )


def flight_fuel(flight: Flight) -> float:
    return max(0.0, flight.fuel) * flight.count / 1000


def flight_needs(
    flight: Flight,
    counted: Collection[str],
    loadouts: Optional[Sequence[Loadout]] = None,
) -> Stock:
    """What a flight takes from its base, if it comes back empty.

    Args:
        loadouts: One for each aircraft, if they are to be changed.
    """
    if loadouts is None:
        loadouts = [member.loadout for member in flight.iter_members()]
    needs = Stock(fuel=max(0.0, flight.fuel) * len(loadouts) / 1000)
    cache: dict[int, Stock] = {}
    for loadout in loadouts:
        # Most flights share one loadout.
        key = id(loadout)
        if key not in cache:
            cache[key] = armament(stores_carried(flight, loadout), counted)
        needs = needs + cache[key]
    return needs


def loadout_from_stock(
    flight: Flight, loadout: Loadout, taken: Optional[Stock] = None
) -> Loadout:
    """The loadout, with something else for the weapons that its base is out of.

    Args:
        taken: What aircraft that aren't planned as flights took from the stock.
    """
    depot = Depot(flight.departure, without=flight)
    if not depot.supplied or not depot.stock.weapons:
        return loadout
    game = flight.coalition.game
    available = loadout
    if game.settings.restrict_weapons_by_date and loadout.date is None:
        # The mission would swap those that don't exist yet for older ones, which have to
        # be in stock.
        available = loadout.degrade_for_date(
            flight.unit_type, game.date, flight.coalition.faction
        )
    stocked = weapons_in_stock_only(
        available,
        flight.unit_type,
        (depot.free - (taken or Stock())).at_least_zero().weapons,
        flight.count,
    )
    return loadout if stocked is available else stocked


_replaced: list[Flight] = []


@contextmanager
def without_needs_of(flight: Flight) -> Iterator[None]:
    """While another flight is planned in place of this one."""
    _replaced.append(flight)
    try:
        yield
    finally:
        _replaced.remove(flight)


class Depot:
    def __init__(self, cp: ControlPoint, without: Optional[Flight] = None) -> None:
        """
        Args:
            without: A flight whose needs don't count, because it is being changed.
        """
        self.cp = cp
        self.supplied = _is_supplied(cp)
        self.stock = (cp.base.stock or Stock()) if self.supplied else Stock()
        self.without = without

    @property
    def counted(self) -> Collection[str]:
        """The names of the weapons that are counted one by one."""
        return self.stock.weapons

    def _flights(self) -> Iterator[Flight]:
        if not self.supplied:
            return
        for flight in self.cp.coalition.game.db.flights.objects.values():
            if (
                flight.departure is self.cp
                and flight is not self.without
                and flight not in _replaced
                and flight.coalition is self.cp.coalition
            ):
                yield flight

    @cached_property
    def planned(self) -> Stock:
        return total(flight_needs(f, self.stock.weapons) for f in self._flights())

    @cached_property
    def free(self) -> Stock:
        return (self.stock - self.planned).at_least_zero()

    def sorties_left(self, squadron: Squadron) -> Optional[int]:
        """How many more of its aircraft can be fuelled. None if that never ends."""
        if not self.supplied:
            return None
        # Asked for each squadron and mission, so without looking at the weapons.
        fuel = self.stock.fuel - sum(flight_fuel(f) for f in self._flights())
        return int(max(0.0, fuel) / max(sortie_fuel(squadron), NEGLIGIBLE))

    def can_fuel(self, squadron: Squadron, count: int) -> bool:
        for flight in _replaced:
            same = flight.unit_type == squadron.aircraft
            if same and flight.departure is self.cp and flight.count >= count:
                # It gets the fuel of the other.
                return True
        left = self.sorties_left(squadron)
        return left is None or left >= count

    def can_arm(self, squadron: Squadron, task: FlightType, count: int) -> bool:
        """True if there are munitions for that many more aircraft on such a mission.

        For planning, so without looking at what each of them carries.
        """
        if not self.supplied or not (task.is_air_to_ground or task.is_air_to_air):
            return True
        if self.counted and not self._has_weapons(squadron, task, count):
            return False
        load = self._usual_load(squadron, task)
        if load <= 0:
            return True
        promised = sum(
            self._usual_load(f.squadron, f.flight_type) * f.count
            for f in self._flights()
        )
        return self.stock.munitions + NEGLIGIBLE >= promised + load * count

    def _usual_load(self, squadron: Squadron, task: FlightType) -> float:
        if task.is_air_to_ground:
            return munitions_for_attack(squadron, task)
        if task.is_air_to_air and not self.counted:
            return AIR_TO_AIR_MUNITIONS
        return 0.0

    def _has_weapons(self, squadron: Squadron, task: FlightType, count: int) -> bool:
        """True if there is anything to hang on that many aircraft for a mission."""
        loadout = dated_loadout(self.cp.coalition, squadron.aircraft, task)
        usual = [s for s in stores_on(loadout) if is_for(s, task)]
        if not usual or any(s.name not in self.counted for s in usual):
            return True
        stocked = weapons_in_stock_only(
            loadout, squadron.aircraft, self.free.weapons, count
        )
        return any(is_for(store, task) for store in stores_on(stocked))

    def left_unarmed(self, flight: Flight) -> bool:
        """True if the base had nothing for the mission of a flight that is planned."""
        task = flight.flight_type
        if not self.supplied or not self.counted:
            return False
        loadout = dated_loadout(flight.coalition, flight.unit_type, task)
        if not any(is_for(store, task) for store in stores_on(loadout)):
            # Not for want of supplies.
            return False
        return not any(
            is_for(store, task)
            for member in flight.iter_members()
            for store in stores_carried(flight, member.loadout)
        )

    def missing_for(self, needs: Stock) -> Optional[str]:
        """What there isn't enough of, for a message. None if there is."""
        if not self.supplied:
            return None
        free = self.free
        if needs.fuel > free.fuel + NEGLIGIBLE:
            return (
                f"{self.cp.name} has {free.fuel:.0f} t of fuel left for this turn, "
                f"and this takes {needs.fuel:.0f} t."
            )
        if needs.munitions > free.munitions + NEGLIGIBLE:
            return (
                f"{self.cp.name} has {free.munitions:.0f} t of munitions left for "
                f"this turn, and this takes {needs.munitions:.0f} t."
            )
        for name, count in needs.weapons.items():
            left = free.weapons.get(name, 0)
            if count > left:
                return (
                    f"{self.cp.name} has {left} x {name} left for this turn, and "
                    f"this takes {count}."
                )
        return None
