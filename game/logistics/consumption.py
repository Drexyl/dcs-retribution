"""What a mission used up, and what was carried from base to base in it."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator, Mapping
from typing import Optional, TYPE_CHECKING

from .arsenal import Kind, armament, stores_carried
from .depot import supplies_enabled
from .needs import MISSILE_WEIGHT
from .stock import Stock
from .supplychain import SupplyChain, SupplyDelivery

if TYPE_CHECKING:
    from game import Game
    from game.ato.flight import Flight
    from game.ato.loadouts import Loadout
    from game.debriefing import Debriefing
    from game.reckoningresults import SortieUse
    from game.theater import ControlPoint

#: What an aircraft uses if the mission didn't report it: most of its fuel, everything
#: meant for the ground, and a few of its air to air missiles.
ESTIMATED_FUEL = 0.8
ESTIMATED_WEAPONS = {Kind.AIR_TO_AIR: 0.25, Kind.ROCKET: 1.0, Kind.OTHER: 1.0}
EVERYTHING = {kind: 1.0 for kind in Kind}


class MissionConsumption:
    def __init__(self, game: Game, debriefing: Debriefing) -> None:
        self.game = game
        self.debriefing = debriefing
        self.results = debriefing.state_data.reckoning
        self.use: dict[ControlPoint, Stock] = defaultdict(Stock)

    def commit(self) -> None:
        if not supplies_enabled(self.game):
            return
        for flight, units in self._flights():
            self._add_flight(flight, units)
        for base, shots in self.results.site_shots.items():
            cp = self._base(str(base))
            if cp is not None:
                self.use[cp].munitions += shots * MISSILE_WEIGHT
        # First, or what the flights burnt could be carried away as well.
        for cp, used in self.use.items():
            if cp.base.stock is not None:
                cp.base.stock.remove(used)
        for run in self.results.supply_runs:
            origin, to = self._base(str(run.origin)), self._base(str(run.destination))
            if origin is None or to is None or origin.captured is not to.captured:
                continue
            SupplyChain(origin.coalition).deliver(
                SupplyDelivery(origin, to, run.kind, run.tonnes)
            )

    def _base(self, ident: str) -> Optional[ControlPoint]:
        for cp in self.game.theater.controlpoints:
            if str(cp.id) == ident:
                return cp
        return None

    def _flights(self) -> Iterator[tuple[Flight, list[str]]]:
        """Every flight, with the names of its aircraft in the mission."""
        flown: dict[int, tuple[Flight, list[str]]] = {}
        for name, entry in self.debriefing.unit_map.aircraft.items():
            flown.setdefault(id(entry.flight), (entry.flight, []))[1].append(name)
        yield from flown.values()
        # Those that were over before the mission began.
        for coalition in (self.game.blue, self.game.red):
            for package in coalition.ato.packages:
                for flight in package.flights:
                    if id(flight) not in flown:
                        yield flight, []

    def _add_flight(self, flight: Flight, units: list[str]) -> None:
        lost = set(self.debriefing.state_data.killed_aircraft)
        reports = {report.unit: report for report in self.results.sorties}
        reported = "supply" in self.results.working_modules
        loadouts = [member.loadout for member in flight.iter_members()]
        for index, loadout in enumerate(loadouts):
            unit = units[index] if index < len(units) else None
            if flight.package not in flight.coalition.ato.packages and (
                unit not in reports
            ):
                # Parked for the looks, or an alert fighter that stayed on the ground.
                continue
            if unit in lost:
                self._add_sortie(flight, loadout, 1.0, EVERYTHING)
            elif unit is not None and reported:
                # One that isn't mentioned stayed on the ground.
                if (report := reports.get(unit)) is not None:
                    self._add_reported(flight, loadout, report)
            else:
                self._add_sortie(flight, loadout, ESTIMATED_FUEL, ESTIMATED_WEAPONS)

    def _add_reported(
        self, flight: Flight, loadout: Loadout, report: SortieUse
    ) -> None:
        capacity = flight.fuel / 1000
        share = report.fuel / 1000 / capacity if capacity > 0 else 0.0
        fired = {kind: report.fired.get(kind.value, 0.0) for kind in Kind}
        self._add_sortie(flight, loadout, share, fired)

    def _add_sortie(
        self, flight: Flight, loadout: Loadout, fuel: float, fired: Mapping[Kind, float]
    ) -> None:
        base = flight.departure
        if base.base.stock is None or base.captured is not flight.coalition.player:
            return
        used = self.use[base]
        used.fuel += flight.fuel / 1000 * fuel
        counted = base.base.stock.weapons
        stores = stores_carried(flight, loadout)
        for kind in Kind:
            if share := fired[kind]:
                load = armament([s for s in stores if s.kind is kind], counted)
                used.add(load.part(share))
