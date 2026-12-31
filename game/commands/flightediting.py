"""Changing one flight: its aircraft, crew, weapons and route."""

from __future__ import annotations

import logging
from abc import abstractmethod
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any, ClassVar, Final
from uuid import UUID

from dcs.unitpropertydescription import UnitPropertyDescription

from game.ato import Flight, FlightType
from game.ato.closestairfields import ClosestAirfields
from game.ato.flightmember import FlightMember, apply_default_player_laser_code
from game.ato.flightplans.custom import CustomFlightPlan
from game.ato.flightplans.formationattack import FormationAttackFlightPlan
from game.ato.flightplans.planningerror import PlanningError
from game.ato.flightplans.standard import StandardLayout
from game.ato.flightplans.waypointbuilder import WaypointBuilder
from game.ato.flightwaypoint import FlightWaypoint
from game.ato.flightwaypointtype import FlightWaypointType
from game.ato.loadouts import Loadout
from game.ato.memberproperties import check_value, is_editable
from game.ato.savedpayloads import back_up_payloads, save_payload
from game.ato.starttype import StartType
from game.data.weapons import Pylon, Weapon
from game.intel.knowledge import knows_composition
from game.lasercodes import LaserCode
from game.squadrons import Pilot, Squadron
from game.squadrons.liveries import available_liveries
from game.theater import ControlPoint, OffMapSpawn, Player
from game.logistics.depot import (
    Depot,
    flight_needs,
    loadout_from_stock,
    without_needs_of,
)
from game.logistics.stock import Stock
from game.transfers import Airlift
from game.utils import feet, nautical_miles
from game.viewer import Permission
from .command import Command, CommandContext
from .comms import ANY_RADIO, check_beacon_name, check_callsign, check_frequency
from .comms import check_tacan
from .errors import InvalidCommandError
from .planning import AtoCommand, refresh_tot

MAX_FLIGHT_SIZE = 4
MAX_ALTITUDE_FT = 60000
MAX_NAME_LENGTH = 80
MAX_TOT_OFFSET = timedelta(minutes=59, seconds=59)

#: Waypoints whose altitude isn't part of the cruise. Setting them all at once would
#: break the plan: the airfields' own points, alternate landing fields, targets, helo
#: landing zones, and points tied to a tanker's orbit.
FIXED_ALTITUDE_WAYPOINTS = frozenset(
    {
        FlightWaypointType.TAKEOFF,
        FlightWaypointType.DESCENT_POINT,
        FlightWaypointType.LANDING_POINT,
        FlightWaypointType.DIVERT,
        FlightWaypointType.CARGO_STOP,
        FlightWaypointType.TARGET_POINT,
        FlightWaypointType.TARGET_GROUP_LOC,
        FlightWaypointType.TARGET_SHIP,
        FlightWaypointType.PICKUP_ZONE,
        FlightWaypointType.DROPOFF_ZONE,
        FlightWaypointType.REFUEL,
        FlightWaypointType.RECOVERY_TANKER,
        FlightWaypointType.BULLSEYE,
    }
)


class Unchanged:
    """Marks an option that a request left out, where None has its own meaning."""


UNCHANGED: Final = Unchanged()


def check_name(name: str | None, what: str) -> str | None:
    name = (name or "").strip()
    if not name:
        return None
    # The separator between the parts of a unit's name in the mission.
    if "|" in name:
        raise InvalidCommandError(f"Don't use | in the name of a {what}.")
    if len(name) > MAX_NAME_LENGTH or not name.isprintable():
        raise InvalidCommandError(
            f"Use up to {MAX_NAME_LENGTH} ordinary characters for the name."
        )
    return name


def available_tasks(flight: Flight) -> list[FlightType]:
    """What the flight could do at its target instead."""
    return tasks_against(flight.package.target, flight.coalition)


def tasks_against(target: Any, coalition: Any) -> list[FlightType]:
    ctld = coalition.game.settings.plugin_option("ctld")
    return [
        task
        for task in target.mission_types(coalition.player)
        # CTLD is what loads and unloads the troops.
        if (task is not FlightType.AIR_ASSAULT or ctld)
        # Only missile sites offer it, which would give away what they are.
        and (task is not FlightType.SCUD_HUNT or knows_composition(coalition, target))
    ]


def divert_fields(flight: Flight) -> list[ControlPoint]:
    return divert_fields_for(flight.coalition, flight.unit_type)


def divert_fields_for(coalition: Any, aircraft: Any) -> list[ControlPoint]:
    return sorted(
        (
            cp
            for cp in coalition.game.theater.controlpoints
            if cp.captured is coalition.player and cp.can_operate(aircraft)
        ),
        key=lambda cp: cp.name,
    )


def alternative_squadrons(flight: Flight) -> list[Squadron]:
    with without_needs_of(flight):
        return [
            squadron
            for squadron in flight.coalition.air_wing.best_squadrons_for(
                flight.package.target,
                flight.flight_type,
                flight.count,
                flight.is_helo,
                this_turn=True,
                ignore_range=True,
            )
            if squadron is not flight.squadron
        ]


def bulk_altitude_applies(waypoint: FlightWaypoint) -> bool:
    return (
        waypoint.waypoint_type not in FIXED_ALTITUDE_WAYPOINTS
        and waypoint.alt_type != "RADIO"
    )


@contextmanager
def plan_restored_on_failure(flight: Flight, what: str) -> Iterator[None]:
    """Puts the route back, and tells the user, if a new one can't be worked out."""
    builder = flight._flight_plan_builder
    waypoints = flight.package.waypoints
    task = flight.flight_type
    try:
        yield
    except InvalidCommandError:
        flight._flight_plan_builder = builder
        flight.package.waypoints = waypoints
        flight.flight_type = task
        raise
    except Exception as ex:
        flight._flight_plan_builder = builder
        flight.package.waypoints = waypoints
        flight.flight_type = task
        logging.exception("Could not %s", what)
        reason = f" {ex}" if isinstance(ex, PlanningError) else ""
        raise InvalidCommandError(f"That can't be planned.{reason}") from ex


class FlightCommand(AtoCommand):
    #: True if it can't be done any more once the flight has started.
    before_start: ClassVar[bool] = True

    def __init__(self, flight: Flight) -> None:
        super().__init__(flight.coalition, flight.package)
        self.flight = flight

    @property
    def target_id(self) -> Any:
        return self.flight.id

    def describe(self) -> str:
        return f"{self._verb()} of {self.flight}"

    @abstractmethod
    def _verb(self) -> str:
        """What is being done, such as "change the crew"."""

    def _change(self, context: CommandContext) -> None:
        if self.flight not in self.package.flights:
            raise InvalidCommandError("That flight is no longer in the package.")
        if self.before_start and not self.flight.state.cancelable:
            raise InvalidCommandError("That flight has already started.")
        self._edit(context)
        if self.package.all_flights_waiting_for_start():
            refresh_tot(self.package, context.now)
        # Shared waypoints and the time over target affect the others too.
        context.events.update_flights_in_package(self.package)

    @abstractmethod
    def _edit(self, context: CommandContext) -> None: ...


@dataclass(frozen=True)
class FlightChanges:
    custom_name: str | None | Unchanged = UNCHANGED
    start_type: StartType | Unchanged = UNCHANGED
    divert: ControlPoint | None | Unchanged = UNCHANGED
    tot_offset: timedelta | Unchanged = UNCHANGED
    count: int | Unchanged = UNCHANGED
    fuel_kg: float | Unchanged = UNCHANGED
    same_loadout: bool | Unchanged = UNCHANGED
    same_livery: bool | Unchanged = UNCHANGED
    #: Megahertz and modulation, or None for automatic.
    frequency: tuple[float, str] | None | Unchanged = UNCHANGED
    callsign: tuple[str, int] | None | Unchanged = UNCHANGED
    #: Channel, band and beacon name.
    tacan: tuple[int, str, str | None] | None | Unchanged = UNCHANGED


class EditFlight(FlightCommand):
    def __init__(self, flight: Flight, changes: FlightChanges) -> None:
        super().__init__(flight)
        self.changes = changes

    def _verb(self) -> str:
        return "change the settings"

    def _edit(self, context: CommandContext) -> None:
        # Everything is checked before anything is changed.
        apply = [change for change in self._checked(context) if change is not None]
        for change in apply:
            change()

    def _checked(self, context: CommandContext) -> list[Callable[[], None] | None]:
        self._check_supplies()
        return [
            # First, because this is the only one that can still fail.
            self._route(),
            self._size(),
            self._name(),
            self._start_type(),
            self._fuel(),
            self._sharing(),
            self._comms(),
        ]

    def _size(self) -> Callable[[], None] | None:
        count = self.changes.count
        if isinstance(count, Unchanged) or count == self.flight.count:
            return None
        size = count
        most = min(
            MAX_FLIGHT_SIZE, self.flight.count + self.flight.squadron.untasked_aircraft
        )
        if not 1 <= count <= most:
            raise InvalidCommandError(f"This flight can have 1 to {most} aircraft.")
        had_players = self.flight.client_count > 0

        def change() -> None:
            before = set(map(id, self.flight.roster.members))
            self.flight.resize(size)
            settings = self.flight.coalition.game.settings
            registry = self.flight.coalition.laser_code_registry
            for member in self.flight.iter_members():
                if id(member) not in before:
                    apply_default_player_laser_code(member, settings, registry)
            update_default_start_type(self.flight, had_players)

        return change

    def _check_supplies(self) -> None:
        """Checks the number of aircraft and their fuel together."""
        flight, changes = self.flight, self.changes
        count, fuel = changes.count, changes.fuel_kg
        if isinstance(count, Unchanged):
            count = flight.count
        if isinstance(fuel, Unchanged):
            fuel = flight.fuel
        if count <= flight.count and count * fuel <= flight.count * flight.fuel:
            return
        if count > MAX_FLIGHT_SIZE:
            # The size has a message of its own.
            return
        depot = Depot(flight.departure, without=flight)
        first = flight.roster.members[0].loadout
        loadouts = [m.loadout for m in flight.iter_members()]
        loadouts += [first] * (count - len(loadouts))
        needs = flight_needs(flight, depot.counted, loadouts)
        needs.fuel = max(0.0, fuel) * count / 1000
        if count <= flight.count:
            # Its weapons are loaded already.
            needs = Stock(fuel=needs.fuel)
        if missing := depot.missing_for(needs):
            raise InvalidCommandError(missing)

    def _name(self) -> Callable[[], None] | None:
        name = self.changes.custom_name
        if isinstance(name, Unchanged):
            return None
        checked = check_name(name, "flight")
        return lambda: setattr(self.flight, "custom_name", checked)

    def _start_type(self) -> Callable[[], None] | None:
        start_type = self.changes.start_type
        if isinstance(start_type, Unchanged):
            return None
        required = self.flight.departure.required_aircraft_start_type
        if required is not None and start_type is not required:
            raise InvalidCommandError(
                f"Flights from {self.flight.departure.name} always start "
                f"{required.value.lower()}."
            )
        return lambda: setattr(self.flight, "start_type", start_type)

    def _fuel(self) -> Callable[[], None] | None:
        fuel = self.changes.fuel_kg
        if isinstance(fuel, Unchanged):
            return None
        most = self.flight.unit_type.dcs_unit_type.fuel_max
        if not 0 <= fuel <= most:
            raise InvalidCommandError(f"This aircraft holds up to {most:.0f} kg.")
        return lambda: setattr(self.flight, "fuel", fuel)

    def _sharing(self) -> Callable[[], None] | None:
        flight, roster = self.flight, self.flight.roster
        same_loadout = self.changes.same_loadout
        same_livery = self.changes.same_livery

        def change() -> None:
            if not isinstance(same_loadout, Unchanged):
                flight.use_same_loadout_for_all_members = same_loadout
                if same_loadout:
                    share_loadout(flight)
                else:
                    roster.use_distinct_loadouts_for_each_member()
            if not isinstance(same_livery, Unchanged):
                flight.use_same_livery_for_all_members = same_livery
                if same_livery and roster.members:
                    first = roster.members[0]
                    for member in roster.members[1:]:
                        member.livery = first.livery
                        member.use_livery_set = first.use_livery_set

        return change

    def _comms(self) -> Callable[[], None] | None:
        flight = self.flight
        updates: dict[str, Any] = {}
        frequency = self.changes.frequency
        if frequency is None:
            updates["frequency"] = None
        elif not isinstance(frequency, Unchanged):
            updates["frequency"] = check_frequency(*frequency, radio_ranges(flight))
        callsign = self.changes.callsign
        if callsign is None:
            updates["callsign"] = None
        elif not isinstance(callsign, Unchanged):
            updates["callsign"] = check_callsign(flight, *callsign)
        tacan = self.changes.tacan
        if not isinstance(tacan, Unchanged):
            if not has_tacan(flight):
                raise InvalidCommandError("Only tankers can be given a TACAN channel.")
            if tacan is None:
                updates["tacan"] = updates["tcn_name"] = None
            else:
                number, band, name = tacan
                updates["tacan"] = check_tacan(number, band)
                updates["tcn_name"] = check_beacon_name(name) or flight.tcn_name

        def change() -> None:
            for attribute, value in updates.items():
                setattr(flight, attribute, value)

        return change

    def _route(self) -> Callable[[], None] | None:
        flight = self.flight
        divert, offset = self.changes.divert, self.changes.tot_offset
        if not isinstance(divert, Unchanged) and divert is not None:
            if divert is not flight.divert and divert not in divert_fields(flight):
                raise InvalidCommandError("This flight can't land there.")
        if not isinstance(offset, Unchanged) and abs(offset) > MAX_TOT_OFFSET:
            raise InvalidCommandError("The offset must be under an hour.")

        def change() -> None:
            if not isinstance(divert, Unchanged) and divert is not flight.divert:
                self._change_divert(divert)
            if not isinstance(offset, Unchanged):
                flight.flight_plan.tot_offset = offset

        return change

    def _change_divert(self, divert: ControlPoint | None) -> None:
        flight = self.flight
        before, offset = flight.divert, flight.flight_plan.tot_offset
        flight.divert = divert
        try:
            with plan_restored_on_failure(flight, self.describe()):
                flight.recreate_flight_plan()
        except InvalidCommandError:
            flight.divert = before
            raise
        flight.flight_plan.tot_offset = offset


def radio_ranges(flight: Flight) -> tuple[Any, ...]:
    radio = flight.unit_type.intra_flight_radio
    return ANY_RADIO if radio is None else tuple(radio.ranges)


def has_tacan(flight: Flight) -> bool:
    return flight.flight_type is FlightType.REFUELING and bool(
        flight.unit_type.dcs_unit_type.tacan
    )


def share_loadout(flight: Flight) -> None:
    flight.roster.use_same_loadout_for_all_members()
    if flight.roster.members:
        custom = flight.roster.members[0].use_custom_loadout
        for member in flight.roster.members[1:]:
            member.use_custom_loadout = custom


def update_default_start_type(flight: Flight, had_players: bool) -> None:
    """A flight with players starts the way that the settings say players do.

    https://github.com/dcs-liberation/dcs_liberation/issues/1567
    """
    has_players = flight.client_count > 0
    if (
        has_players is had_players
        or flight.departure.required_aircraft_start_type is not None
    ):
        return
    flight.start_type = flight.coalition.game.settings.start_type_for(
        flight.flight_type, has_players=has_players
    )


class ChangeSquadron(FlightCommand):
    """Hands the flight over to another squadron, which makes it a new flight."""

    replacement: Flight

    def __init__(self, flight: Flight, squadron: Squadron) -> None:
        super().__init__(flight)
        self.squadron = squadron

    def _verb(self) -> str:
        return f"give to {self.squadron} the task"

    def _edit(self, context: CommandContext) -> None:
        with without_needs_of(self.flight):
            self._replace(context)

    def _replace(self, context: CommandContext) -> None:
        old = self.flight
        if self.squadron not in alternative_squadrons(old):
            raise InvalidCommandError(f"{self.squadron} can't take this flight.")
        if not self.squadron.can_be_fuelled(old.count):
            raise InvalidCommandError(
                f"{self.squadron.location.name} doesn't have enough fuel left."
            )
        transport = old.cargo.transport if old.cargo is not None else None
        required = self.squadron.location.required_aircraft_start_type
        new = Flight(
            self.package,
            self.squadron,
            old.count,
            old.flight_type,
            required or old.start_type,
            self._divert_field(),
            custom_name=old.custom_name,
            frequency=old.frequency,
            cargo=old.cargo,
            channel=old.tacan,
            callsign_tcn=old.tcn_name,
        )
        position = self.package.flights.index(old)
        shared = self.package.waypoints
        # Before the old one goes, or the package would lose its shared waypoints.
        self.package.add_flight(new)
        try:
            new.recreate_flight_plan()
        except Exception as ex:
            cargo, new.cargo = new.cargo, None
            self.package.remove_flight(new)
            if cargo is not None:
                cargo.transport = transport
            self.package.waypoints = shared
            logging.exception("Could not %s", self.describe())
            raise InvalidCommandError(f"That can't be planned. {ex}") from ex
        context.events.delete_flight(old)
        self.package.remove_flight(old)
        self.package.flights.remove(new)
        self.package.flights.insert(position, new)
        if new.cargo is not None and transport is not None:
            new.cargo.transport = transport
            if isinstance(transport, Airlift):
                transport.flight = new
        self.replacement = new
        context.events.new_flight(new)

    def _divert_field(self) -> ControlPoint | None:
        coalition = self.flight.coalition
        nearby = ClosestAirfields(
            self.package.target,
            list(coalition.game.theater.control_points_for(coalition.player)),
        ).operational_airfields_within(nautical_miles(150))
        for airfield in nearby:
            if (
                airfield.captured is coalition.player
                and airfield != self.squadron.location
                and airfield.can_operate(self.squadron.aircraft)
                and not isinstance(airfield, OffMapSpawn)
            ):
                return airfield
        return None


class ChangeTask(FlightCommand):
    """Plans the flight again, for the same or for another task."""

    def __init__(self, flight: Flight, task: FlightType) -> None:
        super().__init__(flight)
        self.task = task

    def _verb(self) -> str:
        return f"change to {self.task} the task"

    def _edit(self, context: CommandContext) -> None:
        if self.task not in available_tasks(self.flight):
            raise InvalidCommandError(f"{self.task} isn't possible at this target.")
        with plan_restored_on_failure(self.flight, self.describe()):
            self.flight.set_flight_type(self.task)
            self.flight.recreate_flight_plan(dump_debug_info=True)
        for member in self.flight.iter_members():
            if not member.loadout.is_custom:
                member.loadout = loadout_from_stock(
                    self.flight, Loadout.default_for(self.flight)
                )
        if self.flight.use_same_loadout_for_all_members:
            share_loadout(self.flight)


@dataclass(frozen=True)
class MemberChanges:
    pilot: Pilot | None | Unchanged = UNCHANGED
    is_player: bool | Unchanged = UNCHANGED
    #: The name of a stored loadout.
    loadout: str | Unchanged = UNCHANGED
    #: False goes back to the stored loadout that suits the task.
    custom_loadout: bool | Unchanged = UNCHANGED
    #: The weapon's CLSID for each pylon, or None for an empty one.
    pylons: Mapping[int, str | None] | Unchanged = UNCHANGED
    #: None goes back to the default.
    properties: Mapping[str, Any] | Unchanged = UNCHANGED
    #: The livery's ID, and whether to use the squadron's own set instead.
    livery: tuple[str | None, bool] | Unchanged = UNCHANGED
    #: Whether the targeting pod has a code of its own.
    own_laser_code: bool | Unchanged = UNCHANGED
    weapon_laser_code: int | None | Unchanged = UNCHANGED


class EditFlightMember(FlightCommand):
    def __init__(self, flight: Flight, index: int, changes: MemberChanges) -> None:
        super().__init__(flight)
        self.index = index
        self.changes = changes

    def _verb(self) -> str:
        return f"change aircraft {self.index + 1}"

    def _edit(self, context: CommandContext) -> None:
        if not 0 <= self.index < self.flight.count:
            raise InvalidCommandError("That aircraft is no longer in the flight.")
        member = self.flight.roster.members[self.index]
        changes = [
            self._loadout(member),
            self._properties(member),
            self._livery(member),
            self._crew(member),
            self._laser_codes(member),
        ]
        for change in changes:
            if change is not None:
                change()

    def _crew(self, member: FlightMember) -> Callable[[], None] | None:
        pilot, is_player = self.changes.pilot, self.changes.is_player
        squadron = self.flight.squadron
        new_pilot = member.pilot if isinstance(pilot, Unchanged) else pilot
        # Pilots are compared by their details, and two can have the same ones.
        moved = new_pilot is not member.pilot
        if moved and new_pilot is not None:
            if not any(new_pilot is p for p in squadron.available_pilots):
                raise InvalidCommandError(f"{new_pilot.name} isn't available.")
        if not isinstance(is_player, Unchanged):
            if new_pilot is None:
                raise InvalidCommandError("Choose a pilot first.")
            if is_player and not squadron.aircraft.flyable:
                raise InvalidCommandError("Players can't fly this aircraft.")
        if not moved and isinstance(is_player, Unchanged):
            return None
        had_players = self.flight.client_count > 0

        def change() -> None:
            if moved:
                self.flight.set_pilot(self.index, new_pilot)
            if new_pilot is not None and not isinstance(is_player, Unchanged):
                new_pilot.player = is_player
            self._reconcile_laser_code(member)
            update_default_start_type(self.flight, had_players)

        return change

    def _reconcile_laser_code(self, member: FlightMember) -> None:
        if member.is_player:
            if member.tgp_laser_code is None:
                coalition = self.flight.coalition
                apply_default_player_laser_code(
                    member, coalition.game.settings, coalition.laser_code_registry
                )
        elif member.tgp_laser_code is not None:
            member.release_tgp_laser_code()

    def _check_not_shared(self, shared: bool, what: str) -> None:
        if shared and self.index:
            raise InvalidCommandError(
                f"The whole flight uses the first aircraft's {what}."
            )

    def _loadout(self, member: FlightMember) -> Callable[[], None] | None:
        name, custom = self.changes.loadout, self.changes.custom_loadout
        pylons = self.changes.pylons
        if all(isinstance(c, Unchanged) for c in (name, custom, pylons)):
            return None
        flight = self.flight
        self._check_not_shared(flight.use_same_loadout_for_all_members, "loadout")
        loadout = member.loadout
        if not isinstance(name, Unchanged):
            loadout = find_loadout(flight, name)
        elif custom is False and loadout.is_custom:
            loadout = Loadout.default_for(flight)
        if custom is True or not isinstance(pylons, Unchanged):
            if not loadout.is_custom:
                loadout = fitted_loadout(flight, member, loadout).derive_custom(
                    "Custom"
                )
            else:
                loadout = loadout.clone()
        if not isinstance(pylons, Unchanged):
            for number, clsid in pylons.items():
                weapon = None if clsid is None else self._weapon(number, clsid)
                if loadout.pylons.get(number) != weapon:
                    loadout.pylons[number] = weapon
                    loadout.pylon_settings.pop(number, None)

        self._check_stock(loadout)

        def change() -> None:
            member.loadout = loadout
            member.use_custom_loadout = loadout.is_custom
            if flight.use_same_loadout_for_all_members:
                share_loadout(flight)

        return change

    def _check_stock(self, loadout: Loadout) -> None:
        """Complains about weapons that aren't there, but not about the fuel."""
        flight = self.flight
        depot = Depot(flight.departure, without=flight)
        shared = flight.use_same_loadout_for_all_members
        before = [m.loadout for m in flight.iter_members()]
        after = [
            loadout if shared or index == self.index else other
            for index, other in enumerate(before)
        ]
        old = flight_needs(flight, depot.counted, before)
        new = flight_needs(flight, depot.counted, after)
        # What was already too much, such as after a convoy was lost, may stay.
        more = Stock(
            0,
            new.munitions if new.munitions > old.munitions else 0,
            {n: c for n, c in new.weapons.items() if c > old.weapons.get(n, 0)},
        )
        if missing := depot.missing_for(more):
            raise InvalidCommandError(missing)

    def _weapon(self, number: int, clsid: str) -> Weapon:
        for pylon, weapons in weapons_by_pylon(self.flight).items():
            if pylon == number:
                for weapon in weapons:
                    if weapon.clsid == clsid:
                        return weapon
        if clsid == "<CLEAN>":
            clean = Weapon.with_clsid(clsid)
            if clean is not None:
                return clean
        raise InvalidCommandError(f"That can't be carried on pylon {number}.")

    def _properties(self, member: FlightMember) -> Callable[[], None] | None:
        values = self.changes.properties
        if isinstance(values, Unchanged):
            return None
        offered = {p.identifier: p for p in editable_properties(self.flight)}
        checked = {}
        for ident, value in values.items():
            if ident not in offered:
                raise InvalidCommandError("This aircraft has no such option.")
            try:
                checked[ident] = check_value(
                    self.flight.unit_type,
                    offered[ident],
                    value,
                    property_date_limit(self.flight),
                )
            except ValueError as ex:
                raise InvalidCommandError(str(ex)) from ex

        def change() -> None:
            for ident, value in checked.items():
                if value is None:
                    member.properties.pop(ident, None)
                else:
                    member.properties[ident] = value

        return change

    def _livery(self, member: FlightMember) -> Callable[[], None] | None:
        if isinstance(self.changes.livery, Unchanged):
            return None
        livery, use_set = self.changes.livery
        shared = self.flight.use_same_livery_for_all_members
        self._check_not_shared(shared, "livery")
        if livery is not None and livery not in available_liveries(
            self.flight.squadron
        ):
            raise InvalidCommandError("This squadron doesn't have that livery.")

        def change() -> None:
            for m in self.flight.roster.members if shared else [member]:
                m.livery = livery
                m.use_livery_set = use_set

        return change

    def _laser_codes(self, member: FlightMember) -> Callable[[], None] | None:
        """Must be checked last, because it reserves a code."""
        own, weapon = self.changes.own_laser_code, self.changes.weapon_laser_code
        if isinstance(own, Unchanged) and isinstance(weapon, Unchanged):
            return None
        pilot, is_player = self.changes.pilot, self.changes.is_player
        if isinstance(is_player, Unchanged):
            flown_by = member.pilot if isinstance(pilot, Unchanged) else pilot
            is_player = flown_by is not None and flown_by.player
        if not is_player:
            raise InvalidCommandError("AI does not use laser codes.")
        chosen: LaserCode | None = None
        if weapon is not None and not isinstance(weapon, Unchanged):
            choices = {
                code.code: code
                for code, _ in weapon_laser_codes(self.flight, member)
                if own is not False or code is not member.tgp_laser_code
            }
            if weapon not in choices:
                raise InvalidCommandError("That laser code isn't available.")
            chosen = choices[weapon]
        reserved: LaserCode | None = None
        if own is True and member.tgp_laser_code is None:
            try:
                reserved = self.flight.coalition.laser_code_registry.alloc_laser_code()
            except RuntimeError as ex:
                raise InvalidCommandError("Every laser code is in use.") from ex

        def change() -> None:
            if reserved is not None:
                if member.tgp_laser_code is None:
                    member.assign_tgp_laser_code(reserved)
                else:
                    # Becoming a player's aircraft already gave it one.
                    reserved.release()
            elif own is False and member.tgp_laser_code is not None:
                member.release_tgp_laser_code()
            if not isinstance(weapon, Unchanged):
                member.weapon_laser_code = chosen

        return change


def weapon_laser_codes(
    flight: Flight, member: FlightMember
) -> list[tuple[LaserCode, str]]:
    """The codes that a player's weapons can be set to, besides the default."""
    codes = []
    if (own := member.tgp_laser_code) is not None:
        codes.append((own, f"Use own code ({own})"))
    for front in flight.coalition.game.theater.conflicts():
        codes.append((front.laser_code, f"JTAC {front.name} ({front.laser_code})"))
    return codes


def property_date_limit(flight: Flight) -> Any:
    game = flight.coalition.game
    return game.date if game.settings.restrict_props_by_date else None


def editable_properties(flight: Flight) -> list[UnitPropertyDescription]:
    return [
        prop
        for prop in flight.unit_type.iter_props()
        if prop.label is not None
        and is_editable(prop)
        and flight.unit_type.should_show_prop(prop.identifier)
        and (flight.client_count or not prop.player_only)
    ]


def find_loadout(flight: Flight, name: str) -> Loadout:
    for loadout in Loadout.iter_for(flight):
        if loadout.name == name:
            return loadout
    raise InvalidCommandError("That loadout no longer exists.")


def weapons_by_pylon(flight: Flight) -> dict[int, list[Weapon]]:
    game = flight.coalition.game
    result = {}
    for pylon in Pylon.iter_pylons(flight.unit_type):
        weapons = (
            pylon.available_on(game.date, flight.coalition.faction)
            if game.settings.restrict_weapons_by_date
            else iter(pylon.allowed)
        )
        result[pylon.number] = sorted(weapons, key=lambda w: w.name)
    return result


def fitted_loadout(flight: Flight, member: FlightMember, loadout: Loadout) -> Loadout:
    """What the aircraft will really carry, given the date of the campaign."""
    game = flight.coalition.game
    if not game.settings.restrict_weapons_by_date:
        return loadout
    # The AI always gets settings that suit the target. Players only if they want.
    overrides = not member.is_player or game.settings.apply_target_overrides_to_loadouts
    return loadout.degrade_for_date(
        flight.unit_type,
        game.date,
        flight.coalition.faction,
        flight.package.target if overrides else None,
    )


class ConfigureWeapon(FlightCommand):
    """Changes the fuze and similar settings of the weapon on a pylon."""

    def __init__(
        self, flight: Flight, index: int, pylon: int, values: Mapping[str, Any] | None
    ) -> None:
        """None resets everything to its default."""
        super().__init__(flight)
        self.index = index
        self.pylon = pylon
        self.values = values

    def _verb(self) -> str:
        return "configure a weapon"

    def _edit(self, context: CommandContext) -> None:
        if not 0 <= self.index < self.flight.count:
            raise InvalidCommandError("That aircraft is no longer in the flight.")
        if self.index and self.flight.use_same_loadout_for_all_members:
            raise InvalidCommandError(
                "The whole flight uses the first aircraft's loadout."
            )
        member = self.flight.roster.members[self.index]
        if not member.loadout.is_custom:
            raise InvalidCommandError("Switch to a custom loadout first.")
        weapon = member.loadout.pylons.get(self.pylon)
        settings = (
            None
            if weapon is None
            else weapon.create_settings(member.loadout.pylon_settings.get(self.pylon))
        )
        if settings is None:
            raise InvalidCommandError("That weapon has nothing to configure.")
        if self.values is None:
            settings.reset_to_defaults()
        else:
            visible = {s.id: s for s in settings.get_visible_settings()}
            for ident, value in self.values.items():
                if ident not in visible or visible[ident].read_only:
                    raise InvalidCommandError("That setting can't be changed.")
                numeric = visible[ident].control != "comboList"
                if numeric and (
                    isinstance(value, bool) or not isinstance(value, (int, float))
                ):
                    raise InvalidCommandError("Enter a number.")
                try:
                    settings.set_value(ident, value)
                except (TypeError, ValueError) as ex:
                    raise InvalidCommandError(
                        f"That isn't a possible value for {visible[ident].label}."
                    ) from ex
        member.loadout.pylon_settings[self.pylon] = settings.to_dict()
        if self.flight.use_same_loadout_for_all_members:
            share_loadout(self.flight)


class WaypointCommand(FlightCommand):
    def __init__(self, flight: Flight, index: int) -> None:
        """Counts the flight plan's own waypoints, of which the takeoff point is 0."""
        super().__init__(flight)
        self.index = index

    def _waypoint(self) -> FlightWaypoint:
        waypoints = self.flight.flight_plan.waypoints
        if not 0 <= self.index < len(waypoints):
            raise InvalidCommandError("That waypoint no longer exists.")
        return waypoints[self.index]

    def _verb(self) -> str:
        return f"change waypoint {self.index}"


def _check_altitude(altitude_ft: float) -> None:
    if not 0 <= altitude_ft <= MAX_ALTITUDE_FT:
        raise InvalidCommandError(
            f"The altitude must be between 0 and {MAX_ALTITUDE_FT} feet."
        )


class EditWaypoint(WaypointCommand):
    def __init__(
        self,
        flight: Flight,
        index: int,
        name: str | None | Unchanged = UNCHANGED,
        altitude_ft: float | Unchanged = UNCHANGED,
    ) -> None:
        super().__init__(flight, index)
        self.name = name
        self.altitude_ft = altitude_ft

    def _edit(self, context: CommandContext) -> None:
        waypoint = self._waypoint()
        name = self.name
        if not isinstance(name, Unchanged):
            name = check_name(name, "waypoint")
        if not isinstance(self.altitude_ft, Unchanged):
            _check_altitude(self.altitude_ft)
            waypoint.alt = feet(self.altitude_ft)
        if not isinstance(name, Unchanged):
            waypoint.apply_name_edit(name or "")


class SetCruiseAltitude(FlightCommand):
    """Sets the altitude of every waypoint that is part of the cruise."""

    def __init__(self, flight: Flight, altitude_ft: float) -> None:
        super().__init__(flight)
        self.altitude_ft = altitude_ft

    def _verb(self) -> str:
        return "set the cruise altitude"

    def _edit(self, context: CommandContext) -> None:
        _check_altitude(self.altitude_ft)
        for waypoint in self.flight.flight_plan.waypoints:
            if bulk_altitude_applies(waypoint):
                waypoint.alt = feet(self.altitude_ft)


class InsertNavPoint(WaypointCommand):
    """Adds a navigation point halfway between a waypoint and the next one."""

    def _verb(self) -> str:
        return f"add a waypoint after {self.index}"

    def _edit(self, context: CommandContext) -> None:
        plan = self.flight.flight_plan
        waypoint = self._waypoint()
        following = next(iter(plan.waypoints[self.index + 1 :]), None)
        if isinstance(plan, CustomFlightPlan):
            plan.layout.custom_waypoints.insert(
                self.index, StandardLayout.get_midpoint(waypoint, following)
            )
            return
        if not isinstance(plan.layout, StandardLayout) or not plan.layout.add_waypoint(
            waypoint, following
        ):
            raise InvalidCommandError(
                "A waypoint can't be added there. Choose another one to add it after."
            )


class CustomPlanNeededError(InvalidCommandError):
    """The change would lose the task's own plan, which the user has to accept."""


class DeleteWaypoint(WaypointCommand):
    """Removes a waypoint, making the plan a custom one if the task needs it."""

    def __init__(self, flight: Flight, index: int, allow_custom: bool) -> None:
        super().__init__(flight, index)
        self.allow_custom = allow_custom

    def _verb(self) -> str:
        return f"delete waypoint {self.index}"

    def _edit(self, context: CommandContext) -> None:
        waypoint = self._waypoint()
        if self.index == 0:
            raise InvalidCommandError("The takeoff point can't be deleted.")
        plan = self.flight.flight_plan
        if isinstance(plan, FormationAttackFlightPlan):
            targets = plan.layout.targets
            # A plan with targets left is still the same plan.
            if waypoint in targets and len(targets) > 1:
                targets.remove(waypoint)
                return
        if plan.layout.delete_waypoint(waypoint):
            return
        if not plan.is_custom:
            if not self.allow_custom:
                raise CustomPlanNeededError(
                    "The task needs that waypoint. Deleting it makes the plan a "
                    "custom one, which no longer follows the package's timing."
                )
            self.flight.degrade_to_custom_flight_plan()
        del self.flight.flight_plan.layout.custom_waypoints[self.index - 1]


class AddWaypoints(FlightCommand):
    def __init__(
        self, flight: Flight, find: Callable[[], list[FlightWaypoint]]
    ) -> None:
        super().__init__(flight)
        self.find = find

    def _verb(self) -> str:
        return "add waypoints"

    def _edit(self, context: CommandContext) -> None:
        waypoints = self.find()
        if not waypoints:
            raise InvalidCommandError("That place is no longer known.")
        self.flight.flight_plan.layout.custom_waypoints.extend(waypoints)


class AddReturnToBase(FlightCommand):
    """Ends a custom plan with a landing at the flight's own base."""

    def _verb(self) -> str:
        return "add a landing"

    def _edit(self, context: CommandContext) -> None:
        landing = WaypointBuilder(self.flight).land(self.flight.arrival)
        if not self.flight.flight_plan.is_custom:
            self.flight.degrade_to_custom_flight_plan()
        self.flight.flight_plan.layout.custom_waypoints.append(landing)


class StoredLoadoutCommand(Command):
    """Writes to the DCS files of whoever runs the app, so it is up to them."""

    permission = Permission.ADMINISTER
    #: The file that was written, or None if there was nothing to do.
    path: Path | None = None

    def __init__(self, flight: Flight) -> None:
        self.flight = flight

    @property
    def side(self) -> Player:
        return self.flight.blue

    @property
    def target_id(self) -> UUID:
        return self.flight.id


class SaveLoadout(StoredLoadoutCommand):
    def __init__(self, flight: Flight, index: int, name: str) -> None:
        super().__init__(flight)
        self.index = index
        self.name = name

    def describe(self) -> str:
        return f"save the loadout {self.name} for {self.flight.unit_type}"

    def _apply(self, context: CommandContext) -> None:
        if not 0 <= self.index < self.flight.count:
            raise InvalidCommandError("That aircraft is no longer in the flight.")
        name = check_name(self.name, "loadout")
        if name is None:
            raise InvalidCommandError("Give the loadout a name.")
        member = self.flight.roster.members[self.index]
        try:
            self.path = save_payload(self.flight.unit_type, member.loadout, name)
        except (OSError, KeyError, SyntaxError) as ex:
            logging.exception("Could not save a loadout")
            raise InvalidCommandError(
                "The mission editor's loadouts couldn't be read or written."
            ) from ex


class BackUpLoadouts(StoredLoadoutCommand):
    def describe(self) -> str:
        return f"back up the loadouts of {self.flight.unit_type}"

    def _apply(self, context: CommandContext) -> None:
        try:
            self.path = back_up_payloads(self.flight.unit_type)
        except OSError as ex:
            logging.exception("Could not back up loadouts")
            raise InvalidCommandError("The loadouts couldn't be copied.") from ex
