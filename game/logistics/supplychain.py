"""Production, use and shipments of one side's supplies."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import datetime
from functools import cached_property
from typing import TYPE_CHECKING

from dcs.vehicles import Unarmed

from game.ato.flighttype import FlightType
from game.data.units import UnitClass
from game.dcs.groundunittype import GroundUnitType
from game.settings.logistics import LogisticsLevel
from game.theater.transitnetwork import NoPathError, TransitConnection
from game.transfers import AirliftPlanner, SupplyOrder

from .depot import SHORT, base_level, supplies_enabled
from .needs import (
    TURNS_IN_STOCK,
    capacity_of,
    demand_of,
    front_line_use,
    industry_of,
    sources_of,
    total,
)
from .stock import Stock

if TYPE_CHECKING:
    from game.coalition import Coalition
    from game.sim import GameUpdateEvents
    from game.squadrons import Squadron
    from game.theater import ControlPoint

#: Tonnes on one lorry, which stands for a few real ones. If that isn't enough they are
#: loaded higher, since DCS struggles with long convoys.
LORRY_LOAD = 25
MOST_LORRIES = 8
#: Tonnes on one aircraft's half of the lorries, for the same reason.
AIR_LOAD = 12
#: Not worth sending. In tonnes.
SMALLEST_SHIPMENT = 5
#: Turns of the whole side's needs that the sources keep between them.
TURNS_AT_SOURCES = 2
#: The share of what it should have that a source doesn't send away.
KEPT_AT_SOURCE = 0.3
#: What a base gets that no convoy or ship can reach, as a share of what it needs. It
#: comes by ways that the campaign doesn't show. A side's few transport aircraft can only
#: bring the rest, and without any of them the base would be useless for good.
CUT_OFF_SHARE = 0.75


@dataclass(frozen=True)
class SupplyDelivery:
    """What a player or a script moved between two bases during a mission."""

    origin: ControlPoint
    destination: ControlPoint
    #: "fuel", "munitions" or "weapons".
    kind: str
    tonnes: float


@dataclass(frozen=True)
class SupplyRoute:
    """How shipments get from a source to a base."""

    source: ControlPoint
    cost: float
    turns: int
    #: True if a part of the way takes a transport aircraft.
    by_air: bool


class SupplyChain:
    def __init__(self, coalition: Coalition) -> None:
        self.coalition = coalition
        self.game = coalition.game
        self._reached: dict[ControlPoint, dict[ControlPoint, SupplyRoute]] = {}

    @property
    def enabled(self) -> bool:
        return supplies_enabled(self.game) and not self.coalition.player.is_neutral

    @property
    def bases(self) -> list[ControlPoint]:
        return list(self.game.theater.control_points_for(self.coalition.player))

    def prepare(self) -> None:
        """Works out what each base should have, and fills those that are new."""
        if not self.enabled:
            return
        bases = self.bases
        demands = {cp: demand_of(cp) for cp in bases}
        sources = self._sources
        supplied_from = self._demand_by_source(demands)
        started = any(cp.base.stock is not None for cp in bases)
        # Also when a campaign goes from Simple to Full.
        first_weapons = not any(cp.base.stock and cp.base.stock.weapons for cp in bases)
        share = self.game.settings.starting_supplies / 100
        for cp in bases:
            target = demands[cp].scaled(TURNS_IN_STOCK)
            if cp in sources:
                target = target + supplied_from[cp].scaled(TURNS_AT_SOURCES)
            cp.base.stock_target = target
            if self.game.turn <= 1:
                # Until the first mission, supplies follow the forces that are bought.
                present = self._stock_of(cp) + self.on_the_way(cp) + self._sent_from(cp)
                at_first = self._with_reserve(cp, target).scaled(share)
                self._stock_of(cp).add((at_first - present).at_least_zero())
            elif cp.base.stock is None:
                # A base that turns up later, such as a cheat, starts with nothing.
                cp.base.stock = (
                    Stock() if started else self._with_reserve(cp, target).scaled(share)
                )
            stock = self._stock_of(cp)
            if self.game.settings.logistics is not LogisticsLevel.FULL:
                stock.weapons = {}
                continue
            at_start = target.scaled(share if first_weapons else 0).weapons
            for name, count in at_start.items():
                stock.weapons.setdefault(name, count)

    def _with_reserve(self, cp: ControlPoint, target: Stock) -> Stock:
        """With what a distant base needs until its first shipment arrives."""
        more = self._turns_to(cp) + 2 - TURNS_IN_STOCK
        return target + demand_of(cp).scaled(more) if more > 0 else target

    def end_turn(self, now: datetime, events: GameUpdateEvents) -> None:
        """Once per turn, after the shipments under way have moved."""
        if not self.enabled:
            return
        self.prepare()
        if self.game.turn <= 1:
            # Turn 0 was only for buying the forces that these supplies are for.
            return
        self._produce()
        for cp in self.bases:
            stock, target = self._stock_of(cp), cp.base.stock_target or Stock()
            stock.remove(front_line_use(cp))
            most = capacity_of(cp, self._with_reserve(cp, target))
            for name, count in stock.weapons.items():
                # Left over from a squadron that moved away.
                most.weapons.setdefault(name, count)
            stock.limit(most)
        if self._ships_automatically:
            self._ship(now, events)
        self._report()

    @property
    def _ships_automatically(self) -> bool:
        if self.coalition.player.is_blue:
            return self.game.settings.automate_supplies
        return self.coalition.plans_automatically

    def _produce(self) -> None:
        bases = self.bases
        demands = {cp: demand_of(cp) for cp in bases}
        sources = self._sources
        fuel, arms = industry_of(bases)
        rate = (
            self.game.settings.supply_production
            if self.coalition.player.is_blue
            else self.game.settings.supply_production_red
        ) / 100

        def made(demand: Stock) -> Stock:
            return Stock(
                demand.fuel * rate * fuel,
                demand.munitions * rate * arms,
                {
                    # At least one, or a rare weapon would never be made again.
                    name: math.ceil(count * rate * arms)
                    for name, count in demand.weapons.items()
                },
            )

        for cp in bases:
            if cp.is_fleet and cp not in sources:
                # Fleets are replenished at sea.
                self._stock_of(cp).add(made(demands[cp]))
        for cp, demand in self._demand_by_source(demands).items():
            self._stock_of(cp).add(made(demand))

    def _demand_by_source(
        self, demands: dict[ControlPoint, Stock]
    ) -> dict[ControlPoint, Stock]:
        """What each source needs for itself and for the bases that it is nearest to.

        Production follows this. In equal parts it would pile up at a quiet source
        while the bases around a busy one run dry.
        """
        served: dict[ControlPoint, Stock] = {cp: Stock() for cp in self._sources}
        cut_off = self._cut_off_sources
        for cp, demand in demands.items():
            if cp.is_fleet and cp not in served:
                continue
            suppliers = [route.source for route in self._suppliers.get(cp, [])]
            if cp not in served and not suppliers:
                continue
            nearest = cp if cp in served else suppliers[0]
            if nearest in cut_off:
                real = next((s for s in suppliers if s not in cut_off), None)
                if real is not None:
                    rest = demand.scaled(1 - CUT_OFF_SHARE)
                    served[real] = served[real] + rest
                demand = demand.scaled(CUT_OFF_SHARE)
            served[nearest] = served[nearest] + demand
        return served

    @staticmethod
    def _stock_of(cp: ControlPoint) -> Stock:
        if cp.base.stock is None:
            cp.base.stock = Stock()
        return cp.base.stock

    @cached_property
    def _sources(self) -> list[ControlPoint]:
        real = sources_of(self.coalition.player, self.bases)
        reached = {to for source in real for to in self._reach_overland(source)}
        left = [
            cp
            for cp in self.bases
            if cp not in reached
            and cp not in real
            and not cp.is_fleet
            and not cp.is_offmap
        ]
        added: list[ControlPoint] = []
        while left:
            # One for each group of bases that are connected with each other.
            source = sources_of(self.coalition.player, left)[0]
            added.append(source)
            reached = {source, *self._reach_overland(source)}
            left = [cp for cp in left if cp not in reached]
        return real + added

    @cached_property
    def _cut_off_sources(self) -> list[ControlPoint]:
        """The sources that only are ones because nothing else reaches them."""
        real = sources_of(self.coalition.player, self.bases)
        if all(cp.is_offmap for cp in real) and not any(
            map(self._reach_overland, real)
        ):
            # Everything the side has comes this way.
            return []
        return [cp for cp in self._sources if cp not in real]

    def _reach_overland(self, source: ControlPoint) -> set[ControlPoint]:
        """The bases that it can supply without aircraft."""
        return {cp for cp, route in self._reach(source).items() if not route.by_air}

    # Shipments -------------------------------------------------------------------

    def is_source(self, cp: ControlPoint) -> bool:
        return cp in self._sources

    def on_the_way(self, cp: ControlPoint) -> Stock:
        return total(
            order.cargo
            for order in self.coalition.transfers
            if isinstance(order, SupplyOrder) and order.destination is cp
        )

    def _sent_from(self, cp: ControlPoint) -> Stock:
        return total(
            order.cargo
            for order in self.coalition.transfers
            if isinstance(order, SupplyOrder) and order.origin is cp
        )

    def _ship(self, now: datetime, events: GameUpdateEvents) -> None:
        needy = []
        for cp in self.bases:
            if cp.base.stock_target is None or not self._suppliers.get(cp):
                continue
            target = cp.base.stock_target
            if cp in self._sources:
                # Only for itself. What it hands on is made here or comes later.
                target = self._own_needs(cp)
            # Enough for the turns that it takes to get there as well.
            target = target + demand_of(cp).scaled(self._turns_to(cp))
            present = self._stock_of(cp) + self.on_the_way(cp)
            shares = [present.fuel / target.fuel] if target.fuel else []
            shares += [present.munitions / target.munitions] if target.munitions else []
            wanted = (target - present).at_least_zero()
            if not wanted.is_empty:
                needy.append((min(shares, default=1.0), cp.name, cp, wanted))
        # Those that need it most, first.
        by_air = self._room_on_aircraft
        for _, _, cp, wanted in sorted(needy, key=lambda n: n[:2]):
            for route in self._suppliers[cp]:
                source = route.source
                if route.by_air and by_air <= 0:
                    # It would only wait there, and the source has less for others.
                    continue
                cargo = wanted.at_most(self._spare(source, cp)).at_least_zero()
                if cargo.weight >= SMALLEST_SHIPMENT:
                    order = self._order(source, cp, cargo)
                    # Aircraft may take the order in pieces, so look at it before.
                    wanted = (wanted - order.cargo).at_least_zero()
                    if route.by_air:
                        by_air -= order.size
                    self.coalition.transfers.new_transfer(order, now, events)

    @staticmethod
    def _own_needs(cp: ControlPoint) -> Stock:
        return demand_of(cp).scaled(TURNS_IN_STOCK)

    def _spare(self, source: ControlPoint, to: ControlPoint) -> Stock:
        if to in self._sources:
            # Two that are short would send each other the same supplies for ever.
            kept = self._own_needs(source)
        else:
            kept = (source.base.stock_target or Stock()).scaled(KEPT_AT_SOURCE)
        return (self._stock_of(source) - kept).at_least_zero()

    def _turns_to(self, cp: ControlPoint) -> int:
        """How long a shipment from the nearest source takes."""
        suppliers = self._suppliers.get(cp)
        return suppliers[0].turns if suppliers else 0

    @cached_property
    def _suppliers(self) -> dict[ControlPoint, list[SupplyRoute]]:
        """The other sources that can reach each base ashore.

        The nearest comes first, but those that need aircraft come last. There are few.
        """
        found: dict[ControlPoint, list[SupplyRoute]] = {}
        for source in self._sources:
            for cp, route in self._reach(source).items():
                found.setdefault(cp, []).append(route)
        for routes in found.values():
            routes.sort(key=lambda r: (r.by_air, r.cost))
        return found

    def _reach(self, source: ControlPoint) -> dict[ControlPoint, SupplyRoute]:
        """The bases ashore that a shipment gets to."""
        if source not in self._reached:
            self._reached[source] = self._find_reach(source)
        return self._reached[source]

    def _find_reach(self, source: ControlPoint) -> dict[ControlPoint, SupplyRoute]:
        network = self.coalition.transit_network
        reach: dict[ControlPoint, SupplyRoute] = {}
        if source not in network.nodes:
            return reach
        for cp in self.bases:
            if cp is source or cp.is_fleet or cp not in network.nodes:
                continue
            try:
                path, cost = network.shortest_path_with_cost(source, cp)
            except NoPathError:
                continue
            legs = [
                (a, b)
                for a, b in zip([source, *path], path)
                if network.link_type(a, b) is TransitConnection.Airlift
            ]
            if all(self._can_fly(source, a, b) for a, b in legs):
                reach[cp] = SupplyRoute(source, cost, len(path), bool(legs))
        return reach

    def _can_fly(self, source: ControlPoint, a: ControlPoint, b: ControlPoint) -> bool:
        return any(
            AirliftPlanner.can_airlift(s.aircraft, s.location, source, a, b)
            for s in self._transports
        )

    @property
    def _room_on_aircraft(self) -> int:
        """How many more lorries the transport aircraft can take in a turn."""
        room = sum(
            s.owned_aircraft * AirliftPlanner.capacity_of(s.aircraft)
            for s in self._transports
        )
        waiting = sum(
            order.size
            for order in self.coalition.transfers
            if isinstance(order, SupplyOrder) and self._waits_for_aircraft(order)
        )
        return room - waiting

    def _waits_for_aircraft(self, order: SupplyOrder) -> bool:
        if order.transport is not None:
            return False
        if order.request_airflift:
            return True
        # Convoys and ships are only formed again at the start of the turn.
        network = self.coalition.transit_network
        try:
            path = network.shortest_path_between(order.position, order.destination)
        except NoPathError:
            return False
        link = network.link_type(order.position, path[0])
        return link is TransitConnection.Airlift

    @cached_property
    def _transports(self) -> list[Squadron]:
        return [
            squadron
            for squadron in self.coalition.air_wing.auto_assignable_for_task(
                FlightType.TRANSPORT
            )
            if squadron.owned_aircraft
        ]

    def send(
        self,
        origin: ControlPoint,
        destination: ControlPoint,
        cargo: Stock,
        now: datetime,
        events: GameUpdateEvents,
        airlift: bool = False,
    ) -> SupplyOrder:
        order = self._order(origin, destination, cargo, airlift)
        self.coalition.transfers.new_transfer(order, now, events)
        return order

    def _order(
        self,
        origin: ControlPoint,
        destination: ControlPoint,
        cargo: Stock,
        airlift: bool = False,
    ) -> SupplyOrder:
        cargo = Stock(
            cargo.fuel,
            cargo.munitions,
            {name: count for name, count in cargo.weapons.items() if count > 0},
        )
        path = self.coalition.transit_network.shortest_path_between(origin, destination)
        by_air = airlift or (
            self.coalition.transit_network.link_type(origin, path[0])
            is TransitConnection.Airlift
        )
        if by_air and cargo.weight > MOST_LORRIES * AIR_LOAD:
            cargo = cargo.scaled(MOST_LORRIES * AIR_LOAD / cargo.weight)
        count = math.ceil(cargo.weight / (AIR_LOAD if by_air else LORRY_LOAD))
        return SupplyOrder(
            origin,
            destination,
            {self._lorry(): max(1, min(MOST_LORRIES, count))},
            player=self.coalition.player,
            request_airflift=airlift,
            cargo=cargo,
        )

    def _lorry(self) -> GroundUnitType:
        own = [
            unit
            for unit in self.coalition.faction.logistics_units
            if unit.unit_class is UnitClass.LOGISTICS
        ]
        lorries = [u for u in own if "truck" in u.variant_id.lower()]
        if lorries or own:
            return min(lorries or own, key=lambda u: u.variant_id)
        kind = Unarmed.M_818 if self.coalition.player.is_blue else Unarmed.Ural_375
        return next(GroundUnitType.for_dcs_type(kind))

    def _report(self) -> None:
        short = []
        for cp in self.bases:
            level = base_level(cp)
            if level is None or level.lowest >= SHORT:
                continue
            what = "fuel" if level.fuel <= level.munitions else "munitions"
            short.append(f"{cp.name} ({what}, {level.lowest * 100:.0f}%)")
        if short:
            self.game.message(
                "Bases short of supplies",
                ", ".join(short),
                side=self.coalition.player,
            )

    # Missions --------------------------------------------------------------------

    def deliver(self, delivery: SupplyDelivery) -> None:
        """Moves what was carried during a mission, as far as it was there."""
        stock = self._stock_of(delivery.origin)
        cargo = Stock()
        if delivery.kind == "fuel":
            cargo.fuel = delivery.tonnes
        elif delivery.kind == "munitions":
            cargo.munitions = delivery.tonnes
        elif delivery.kind == "weapons":
            cargo.weapons = self._most_needed(delivery)
        moved = stock.remove(cargo)
        self._stock_of(delivery.destination).add(moved)
        logging.info(
            "%s from %s to %s: %s",
            delivery.kind,
            delivery.origin,
            delivery.destination,
            moved,
        )

    def _most_needed(self, delivery: SupplyDelivery) -> dict[str, int]:
        """The guided weapons that the destination lacks most, up to the weight."""
        from .arsenal import weapon_weight

        here = self._stock_of(delivery.origin).weapons
        there = self._stock_of(delivery.destination).weapons
        target = delivery.destination.base.stock_target or Stock()
        chosen: dict[str, int] = {}
        left = delivery.tonnes
        while True:
            candidates = [
                ((there.get(n, 0) + chosen.get(n, 0)) / wanted, n)
                for n, wanted in target.weapons.items()
                if wanted > 0
                and here.get(n, 0) > chosen.get(n, 0)
                and weapon_weight(n) <= left
            ]
            if not candidates:
                return chosen
            name = min(candidates)[1]
            chosen[name] = chosen.get(name, 0) + 1
            left -= max(weapon_weight(name), 0.01)
