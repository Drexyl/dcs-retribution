"""What the window of a base shows."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterator
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import BaseModel

from game.commands.economy import can_manage
from game.commands.revisions import REVISIONS
from game.commands.transfers import supply_destinations
from game.config import RUNWAY_REPAIR_COST
from game.dcs.groundunittype import GroundUnitType
from game.intel.knowledge import knowledge_of, sees_everything
from game.logistics.depot import Depot, supplies_enabled
from game.logistics.effects import effects_on
from game.logistics.stock import Stock
from game.logistics.supplychain import SupplyChain
from game.purchaseadapter import AircraftPurchaseAdapter, GroundUnitPurchaseAdapter
from game.radio.ICLSContainer import ICLSContainer
from game.radio.Link4Container import Link4Container
from game.radio.RadioFrequencyContainer import RadioFrequencyContainer
from game.radio.TacanContainer import TacanContainer
from game.radio.allocations import CommsAllocations
from game.server.ato.models import startup_time
from game.server.lookups import transport_id
from game.server.planning.comms import FrequencyJs, TacanJs
from game.server.planning.packages import NamedJs
from game.theater import (
    AMMO_DEPOT_FRONTLINE_UNIT_CONTRIBUTION,
    CombatStance,
    ControlPoint,
    ControlPointType,
    FREE_FRONTLINE_UNIT_SUPPLY,
    NavalControlPoint,
    ParkingType,
    Player,
    TheaterGroundObject,
)
from game.viewer import Permission, Viewer

if TYPE_CHECKING:
    from game import Game
    from game.squadrons import Squadron

ANY_PARKING = ParkingType(fixed_wing=True, fixed_wing_stol=True, rotary_wing=True)


class CountJs(BaseModel):
    name: str
    count: int

    class Config:
        title = "Count"


class CountGroupJs(BaseModel):
    title: str
    items: list[CountJs]

    class Config:
        title = "CountGroup"


def fleet_of(cp: ControlPoint) -> TheaterGroundObject:
    assert isinstance(cp, NavalControlPoint)
    return cp.find_main_tgo()


class BaseReportJs(BaseModel):
    """What is known about a base that the viewer can't look at."""

    summary: str
    groups: list[CountGroupJs]

    class Config:
        title = "BaseReport"

    @staticmethod
    def of(cp: ControlPoint, side: Player) -> BaseReportJs:
        coalition = cp.coalition.game.coalition_for(side)
        if cp.is_fleet:
            known = knowledge_of(coalition, fleet_of(cp))
            if known is None or not known.is_identified:
                return BaseReportJs(summary="What is there isn't known.", groups=[])
        report = coalition.intel.bases.get(cp.id)
        if report is None:
            return BaseReportJs(summary="What is based here isn't known.", groups=[])
        return BaseReportJs(
            summary=f"Seen on turn {report.turn} ({report.source.value})",
            groups=[
                CountGroupJs(
                    title=title,
                    items=[CountJs(name=name, count=count) for name, count in counts],
                )
                for title, counts in (
                    ("Aircraft", report.aircraft),
                    ("Vehicles", report.vehicles),
                )
            ],
        )


class TradeableJs(BaseModel):
    """Something that can be bought here."""

    id: str
    name: str
    #: Which unit this is, for looking up its description.
    unit_type: str
    price: float
    present: int
    #: Negative when more are being sold than bought.
    ordered: int
    can_buy: bool
    can_sell: bool

    class Config:
        title = "Tradeable"


class DepartureJs(BaseModel):
    id: UUID
    name: str
    destination: str
    units: list[CountJs]

    class Config:
        title = "DepartingTransport"


class FrontJs(BaseModel):
    enemy_id: UUID
    enemy: str
    #: None if the viewer may not know what this side was ordered to do.
    stance: CombatStance | None

    class Config:
        title = "BaseFront"


class IclsJs(BaseModel):
    channel: int
    name: str | None = None
    warning: str | None = None

    class Config:
        title = "Icls"


class BaseCommsJs(BaseModel):
    has_frequency: bool
    frequency: FrequencyJs | None
    has_link4: bool
    link4: FrequencyJs | None
    has_tacan: bool
    tacan: TacanJs | None
    has_icls: bool
    icls: IclsJs | None

    class Config:
        title = "BaseComms"

    @staticmethod
    def of(cp: ControlPoint) -> BaseCommsJs:
        used = CommsAllocations(cp.coalition.game, cp.coalition)
        frequency = link4 = tacan = icls = None
        if isinstance(cp, RadioFrequencyContainer):
            frequency = FrequencyJs.of(cp, cp.frequency, used)
        if isinstance(cp, Link4Container) and cp.link4 is not None:
            link4 = FrequencyJs(
                mhz=cp.link4.mhz,
                modulation=cp.link4.modulation.name,
                warning=(
                    "This is also the air traffic control frequency."
                    if cp.link4 == cp.frequency
                    else used.frequency_warning(cp, cp.link4)
                ),
            )
        if isinstance(cp, TacanContainer):
            tacan = TacanJs.of(cp, used)
        if isinstance(cp, ICLSContainer) and cp.icls_channel is not None:
            icls = IclsJs(
                channel=cp.icls_channel,
                name=cp.icls_name,
                warning=used.icls_warning(cp, cp.icls_channel),
            )
        return BaseCommsJs(
            has_frequency=isinstance(cp, RadioFrequencyContainer),
            frequency=frequency,
            has_link4=isinstance(cp, Link4Container),
            link4=link4,
            has_tacan=isinstance(cp, TacanContainer),
            tacan=tacan,
            has_icls=isinstance(cp, ICLSContainer),
            icls=icls,
        )


class BaseCheatsJs(BaseModel):
    """What the campaign's settings let the admin do."""

    capture: bool
    runway: bool
    front_line: bool

    class Config:
        title = "BaseCheats"


class BaseDetailsJs(BaseModel):
    """Everything about a base that the viewer can look at."""

    aircraft: int
    parking: int
    parking_details: str
    ground_units: int
    ground_units_en_route: int
    ground_units_ordered: int
    #: None unless it is at the front.
    deployable_limit: int | None
    deployable_reason: str
    runway: str
    ammo_depots: int
    ammo_depots_total: int
    has_factory: bool
    present: list[CountGroupJs]
    departures: list[DepartureJs]
    fronts: list[FrontJs]

    class Config:
        title = "BaseDetails"


class BaseManagementJs(BaseModel):
    """What can be bought and moved, for whoever runs the base."""

    budget: float
    #: None if the runway doesn't need to be repaired.
    runway_repair_cost: float | None
    has_hangar: bool
    hangar: str
    aircraft: list[TradeableJs]
    arriving: list[str]
    has_ground_forces: bool
    ground_units: list[TradeableJs]
    transfer_destinations: list[NamedJs]
    supply_destinations: list[NamedJs]

    class Config:
        title = "BaseManagement"


class PlannedFlightJs(BaseModel):
    id: UUID
    description: str
    startup_time: datetime | None

    class Config:
        title = "PlannedFlight"


def flights_from(cp: ControlPoint) -> list[PlannedFlightJs]:
    if cp.captured.is_neutral:
        return []
    flights = [
        PlannedFlightJs(id=f.id, description=str(f), startup_time=startup_time(f))
        for package in cp.coalition.ato.packages
        for f in package.flights
        if f.departure is cp
    ]
    return sorted(flights, key=lambda f: f.startup_time or datetime.max)


class SupplyJs(BaseModel):
    """One thing in stock. Tonnes, or a number of guided weapons."""

    #: "fuel", "munitions" or the name of a weapon.
    id: str
    name: str
    counted: bool
    stock: float
    #: For the flights planned this turn, if they come back with nothing left.
    planned: float
    #: What there should be.
    target: float
    on_the_way: float

    class Config:
        title = "Supply"


class BaseSuppliesJs(BaseModel):
    items: list[SupplyJs]
    #: True if new supplies are made here or arrive from outside the theater.
    is_source: bool
    #: What it means that something is short. Empty if nothing is.
    effects: list[str]

    class Config:
        title = "BaseSupplies"

    @staticmethod
    def of(cp: ControlPoint) -> BaseSuppliesJs | None:
        depot = Depot(cp)
        if not depot.supplied:
            return None
        chain = SupplyChain(cp.coalition)
        stock, planned = depot.stock, depot.planned
        target, coming = cp.base.stock_target or Stock(), chain.on_the_way(cp)

        def item(
            ident: str, name: str, counted: bool, amount: Callable[[Stock], float]
        ) -> SupplyJs:
            return SupplyJs(
                id=ident,
                name=name,
                counted=counted,
                stock=amount(stock),
                planned=amount(planned),
                target=amount(target),
                on_the_way=amount(coming),
            )

        def number_of(weapon: str) -> Callable[[Stock], float]:
            return lambda s: s.weapons.get(weapon, 0)

        return BaseSuppliesJs(
            items=[
                item("fuel", "Fuel", False, lambda s: s.fuel),
                item("munitions", "Munitions", False, lambda s: s.munitions),
                *(
                    item(name, name, True, number_of(name))
                    for name in sorted(stock.weapons)
                    if stock.weapons[name] or target.weapons.get(name)
                ),
            ],
            is_source=chain.is_source(cp),
            effects=effects_on(cp),
        )


class BaseWindowJs(BaseModel):
    id: UUID
    revision: str
    name: str
    side: Player
    #: Only one of these is given.
    details: BaseDetailsJs | None
    report: BaseReportJs | None
    #: The base's own radio channels, for its own side.
    comms: BaseCommsJs | None
    can_edit_comms: bool
    #: What takes off here, in that order. Only for its own side.
    flights: list[PlannedFlightJs]
    #: Fuel and munitions. Null if there is no logistics, or for the other side.
    supplies: BaseSuppliesJs | None
    #: None for those who don't run it.
    management: BaseManagementJs | None
    #: Null for everyone but the admin.
    cheats: BaseCheatsJs | None

    class Config:
        title = "BaseWindow"

    @staticmethod
    def for_viewer(cp: ControlPoint, viewer: Viewer) -> BaseWindowJs:
        game, side = cp.coalition.game, viewer.intel_side
        revision = REVISIONS.of(cp.id)
        visible = side is None or sees_everything(game, side, cp.captured)
        manages = visible and can_manage(game, viewer, cp.captured)
        name = cp.name
        if cp.is_fleet and not visible:
            assert side is not None
            fleet = knowledge_of(game.coalition_for(side), fleet_of(cp))
            if fleet is None or not fleet.is_identified:
                name = "Unidentified ships"
        settings = game.settings
        return BaseWindowJs(
            id=cp.id,
            # Even the fact that something changed is the owner's business.
            revision=revision if viewer.on_side(cp.captured) else "",
            name=name,
            side=cp.captured,
            details=details_of(cp, viewer) if visible else None,
            report=None if visible or side is None else BaseReportJs.of(cp, side),
            comms=BaseCommsJs.of(cp) if viewer.on_side(cp.captured) else None,
            can_edit_comms=viewer.may(Permission.COMMAND_SIDE, cp.captured),
            flights=flights_from(cp) if viewer.on_side(cp.captured) else [],
            supplies=BaseSuppliesJs.of(cp) if viewer.on_side(cp.captured) else None,
            management=management_of(cp) if manages else None,
            cheats=(
                BaseCheatsJs(
                    capture=settings.enable_base_capture_cheat,
                    runway=settings.enable_runway_state_cheat
                    and cp.runway_is_destroyable,
                    front_line=settings.enable_frontline_cheats,
                )
                if viewer.has(Permission.ADMINISTER)
                else None
            ),
        )


def counts(items: dict[str, int]) -> list[CountJs]:
    return [CountJs(name=n, count=c) for n, c in sorted(items.items()) if c > 0]


def units_of(units: dict[GroundUnitType, int]) -> list[CountJs]:
    return counts({u.display_name: count for u, count in units.items()})


def present_at(cp: ControlPoint) -> Iterator[CountGroupJs]:
    by_task: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for aircraft, count in cp.allocated_aircraft(ANY_PARKING).present.items():
        main_task = aircraft.dcs_unit_type.task_default
        task = (main_task and main_task.name) or "Other"
        by_task[task][aircraft.display_name] += count
    for task in sorted(by_task):
        if items := counts(by_task[task]):
            yield CountGroupJs(title=task, items=items)
    yield CountGroupJs(title="Front line units", items=units_of(cp.base.armor))


def parking_details(cp: ControlPoint) -> str:
    only_planes = sum(s.airplanes and not s.helicopter for s in cp.parking_slots)
    only_helicopters = sum(s.helicopter and not s.airplanes for s in cp.parking_slots)
    mixed = sum(s.helicopter and s.airplanes for s in cp.parking_slots)
    helipads = cp.total_aircraft_parking(ParkingType(False, False, True))
    ground_spawns = cp.total_aircraft_parking(ParkingType(False, True, False))
    return (
        f"{only_planes} for airplanes only, {only_helicopters + helipads} for "
        f"helicopters only, {mixed} for either, {ground_spawns} ground spawns"
    )


def enemies_facing(cp: ControlPoint) -> list[ControlPoint]:
    return [
        other
        for other in cp.connected_points
        if not other.is_friendly(cp.captured)
        and not other.captured.is_neutral
        and not cp.captured.is_neutral
    ]


def details_of(cp: ControlPoint, viewer: Viewer) -> BaseDetailsJs:
    game = cp.coalition.game
    departures = []
    if not cp.captured.is_neutral:
        transfers = cp.coalition.transfers
        departures = [
            DepartureJs(
                id=transport_id(t),
                name=t.name,
                destination=t.destination.name,
                units=units_of(t.units),
            )
            for t in (
                *transfers.convoys.departing_from(cp),
                *transfers.cargo_ships.departing_from(cp),
            )
        ]
        allocated = cp.allocated_ground_units(transfers)
        en_route, ordered = allocated.total_transferring, allocated.total_ordered
    else:
        en_route = ordered = 0
    limit = cp.front_line_room_with(cp.active_ammo_depots_count)
    reason = (
        f"{FREE_FRONTLINE_UNIT_SUPPLY}, and "
        f"{AMMO_DEPOT_FRONTLINE_UNIT_CONTRIBUTION} for each ammo depot"
    )
    # The other side mustn't learn from this that supplies are short.
    if viewer.on_side(cp.captured) and limit != cp.frontline_unit_count_limit:
        limit = cp.frontline_unit_count_limit
        reason += ", less because supplies are short"
    # The enemy's orders were never shown, even without fog of war.
    knows_orders = viewer.on_side(cp.captured) and (
        not viewer.is_admin
        or cp.captured.is_blue
        or game.settings.enable_enemy_buy_sell
    )
    return BaseDetailsJs(
        aircraft=cp.allocated_aircraft(ANY_PARKING).total_present,
        parking=cp.total_aircraft_parking(ANY_PARKING),
        parking_details=parking_details(cp),
        ground_units=cp.base.total_armor,
        ground_units_en_route=en_route,
        ground_units_ordered=ordered,
        deployable_limit=limit if cp.has_active_frontline else None,
        deployable_reason=reason,
        runway=str(cp.runway_status),
        ammo_depots=cp.active_ammo_depots_count,
        ammo_depots_total=cp.total_ammo_depots_count,
        has_factory=cp.has_factory,
        present=list(present_at(cp)),
        departures=departures,
        fronts=[
            FrontJs(
                enemy_id=enemy.id,
                enemy=enemy.name,
                stance=(
                    cp.stances.get(enemy.id, CombatStance.DEFENSIVE)
                    if knows_orders
                    else None
                ),
            )
            for enemy in enemies_facing(cp)
        ],
    )


def hangar_status(cp: ControlPoint) -> str:
    allocated = cp.allocated_aircraft(ANY_PARKING)
    parts = [f"{allocated.total_present} present"]
    for count, positive, negative in (
        (allocated.total_ordered, "purchased", "sold"),
        (allocated.total_transferring, "transferring in", "transferring out"),
    ):
        if count:
            parts.append(f"{abs(count)} {positive if count > 0 else negative}")
    most = cp.total_aircraft_parking(ANY_PARKING)
    return f"{allocated.total}/{most} ({', '.join(parts)})"


def squadron_tradeable(squadron: Squadron) -> TradeableJs:
    adapter = AircraftPurchaseAdapter(squadron.location)
    return TradeableJs(
        id=str(squadron.id),
        name=adapter.name_of(squadron),
        unit_type=squadron.aircraft.variant_id,
        price=adapter.price_of(squadron),
        present=adapter.current_quantity_of(squadron),
        ordered=adapter.pending_delivery_quantity(squadron),
        can_buy=adapter.has_pending_sales(squadron) or adapter.can_buy(squadron),
        can_sell=adapter.can_sell_or_cancel(squadron),
    )


def ground_unit_tradeables(cp: ControlPoint, game: Game) -> list[TradeableJs]:
    adapter = GroundUnitPurchaseAdapter(cp, cp.coalition, game, authorized=True)
    can_deliver = cp.has_ground_unit_source(game)
    return [
        TradeableJs(
            id=unit.variant_id,
            name=unit.display_name,
            unit_type=unit.variant_id,
            price=unit.price,
            present=adapter.current_quantity_of(unit),
            ordered=adapter.pending_delivery_quantity(unit),
            can_buy=can_deliver and cp.coalition.budget >= unit.price,
            can_sell=adapter.can_sell_or_cancel(unit),
        )
        for unit in sorted(
            set(cp.coalition.faction.ground_units), key=lambda u: u.display_name
        )
    ]


def transfer_destinations(cp: ControlPoint, game: Game) -> list[NamedJs]:
    network = game.transit_network_for(cp.captured)
    return [
        NamedJs(id=other.id, name=other.name)
        for other in sorted(game.theater.controlpoints, key=lambda c: c.name)
        if other is not cp
        and other.is_friendly(cp.captured)
        and other.can_deploy_ground_units
        and network.has_path_between(cp, other)
    ]


def management_of(cp: ControlPoint) -> BaseManagementJs:
    game, coalition = cp.coalition.game, cp.coalition

    def order(squadron: Squadron) -> tuple[str, str]:
        return squadron.aircraft.display_name, squadron.name

    return BaseManagementJs(
        budget=coalition.budget,
        runway_repair_cost=RUNWAY_REPAIR_COST if cp.runway_can_be_repaired else None,
        has_hangar=cp.cptype is not ControlPointType.FOB
        or cp.has_ground_spawns
        or cp.has_helipads,
        hangar=hangar_status(cp),
        aircraft=[squadron_tradeable(s) for s in sorted(cp.squadrons, key=order)],
        arriving=[
            f"{s.name} ({s.aircraft.display_name}): {s.owned_aircraft} aircraft "
            f"from {s.location.name}"
            for s in sorted(coalition.air_wing.iter_squadrons(), key=order)
            if s.destination is cp
        ],
        has_ground_forces=cp.can_deploy_ground_units,
        ground_units=(
            ground_unit_tradeables(cp, game) if cp.can_deploy_ground_units else []
        ),
        transfer_destinations=transfer_destinations(cp, game),
        supply_destinations=[
            NamedJs(id=other.id, name=other.name)
            for other in (supply_destinations(cp) if cp.base.stock else [])
            if supplies_enabled(game)
        ],
    )
