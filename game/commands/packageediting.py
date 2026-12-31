"""Creating packages and changing what is in them."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from game.ato import Flight, FlightType, Package
from game.ato.flightmember import apply_default_player_laser_code
from game.ato.flightplans.planningerror import PlanningError
from game.ato.loadouts import Loadout
from game.ato.starttype import StartType
from game.commander.missionproposals import ProposedFlight, ProposedMission
from game.commander.packagefulfiller import PackageFulfiller
from game.dcs.aircrafttype import AircraftType
from game.logistics.depot import Depot, flight_needs, loadout_from_stock
from game.profiling import MultiEventTracer
from game.squadrons import Squadron
from game.theater import ControlPoint, MissionTarget
from .command import CommandContext
from .comms import ANY_RADIO, check_frequency
from .errors import InvalidCommandError
from .flightediting import (
    MAX_FLIGHT_SIZE,
    UNCHANGED,
    Unchanged,
    check_name,
    divert_fields_for,
    tasks_against,
)
from .planning import AtoCommand, refresh_tot

if TYPE_CHECKING:
    from game.coalition import Coalition

#: Turns are a quarter of a day long.
MAX_TIME_AHEAD = timedelta(days=1)

#: What an automatically created package can be for.
PRIMARY_TASKS = frozenset(
    {
        FlightType.STRIKE,
        FlightType.OCA_AIRCRAFT,
        FlightType.OCA_RUNWAY,
        FlightType.DEAD,
        FlightType.ANTISHIP,
        FlightType.BAI,
        FlightType.CAS,
        FlightType.ARMED_RECON,
        FlightType.RECON,
        FlightType.AIR_ASSAULT,
        FlightType.KILLBOX,
        FlightType.SCUD_HUNT,
    }
)

#: What can be added to an automatically created package.
SUPPORT_TASKS = (
    FlightType.TARCAP,
    FlightType.ESCORT,
    FlightType.SEAD_ESCORT,
    FlightType.SEAD,
    FlightType.SEAD_SWEEP,
    FlightType.ARMED_RECON,
    FlightType.RECON,
    FlightType.BDA,
    FlightType.REFUELING,
    FlightType.RECOVERY,
)

#: CAS flights stay over friendly troops, so they aren't escorted.
NOT_WITH_CAS = frozenset({FlightType.ESCORT, FlightType.SEAD_ESCORT, FlightType.SEAD})


class CreatePackage(AtoCommand):
    """Adds an empty package for the user to fill."""

    def __init__(self, coalition: Coalition, target: MissionTarget) -> None:
        game = coalition.game
        super().__init__(coalition, Package(target, game.db.flights, auto_asap=True))

    def describe(self) -> str:
        return f"plan a package for {self.package.target.name}"

    def _apply(self, context: CommandContext) -> None:
        if not tasks_against(self.package.target, self.coalition):
            raise InvalidCommandError("There is nothing to be done there.")
        # Replaced as soon as there is a flight whose travel time can be estimated.
        self.package.time_over_target = context.now
        self.coalition.ato.add_package(self.package)
        context.events.update_package(self.package, self.side)

    def _change(self, context: CommandContext) -> None: ...

    @property
    def target_id(self) -> None:
        return None


@dataclass(frozen=True)
class PackageChanges:
    custom_name: str | None | Unchanged = UNCHANGED
    time_over_target: datetime | Unchanged = UNCHANGED
    auto_asap: bool | Unchanged = UNCHANGED
    #: Megahertz and modulation, or None for automatic.
    frequency: tuple[float, str] | None | Unchanged = UNCHANGED


class EditPackage(AtoCommand):
    def __init__(
        self, coalition: Coalition, package: Package, changes: PackageChanges
    ) -> None:
        super().__init__(coalition, package)
        self.changes = changes

    def describe(self) -> str:
        return f"change {self._describe_package()}"

    def _change(self, context: CommandContext) -> None:
        name, tot = self.changes.custom_name, self.changes.time_over_target
        asap, frequency = self.changes.auto_asap, self.changes.frequency
        retimed = not isinstance(tot, Unchanged) or not isinstance(asap, Unchanged)
        if retimed and not self.package.all_flights_waiting_for_start():
            raise InvalidCommandError("Part of this package has already started.")
        if not isinstance(tot, Unchanged):
            if asap is True or (isinstance(asap, Unchanged) and self.package.auto_asap):
                raise InvalidCommandError("Turn ASAP off to choose the time yourself.")
            if abs(tot - context.now) > MAX_TIME_AHEAD:
                raise InvalidCommandError("Choose a time within a day of this turn.")
        checked_name = (
            None if isinstance(name, Unchanged) else check_name(name, "package")
        )
        if frequency is None:
            self.package.frequency = None
        elif not isinstance(frequency, Unchanged):
            self.package.frequency = check_frequency(*frequency, ANY_RADIO)
        if not isinstance(name, Unchanged):
            self.package.custom_name = checked_name
        if not isinstance(asap, Unchanged):
            self.package.auto_asap = asap
        if not isinstance(tot, Unchanged):
            self.package.time_over_target = tot
        if self.package.flights:
            refresh_tot(self.package, context.now)
        context.events.update_flights_in_package(self.package)


@dataclass(frozen=True)
class NewFlight:
    task: FlightType
    squadron: Squadron
    size: int
    start_type: StartType | None = None
    divert: ControlPoint | None = None
    loadout: str | None = None
    custom_name: str | None = None


def capable_squadrons(
    coalition: Coalition, task: FlightType, aircraft: AircraftType
) -> list[Squadron]:
    return [
        squadron
        for squadron in coalition.air_wing.squadrons_for(aircraft)
        if squadron.capable_of(task)
        and squadron.untasked_aircraft
        and squadron.location.runway_is_operational()
    ]


def largest_flight(squadron: Squadron) -> int:
    return min(
        MAX_FLIGHT_SIZE, squadron.untasked_aircraft, squadron.aircraft.max_group_size
    )


class PlanFlight(AtoCommand):
    """Adds a flight to a package."""

    flight: Flight

    def __init__(self, coalition: Coalition, package: Package, new: NewFlight) -> None:
        super().__init__(coalition, package)
        self.new = new

    def describe(self) -> str:
        return (
            f"add {self.new.size} x {self.new.squadron.aircraft} "
            f"for {self.new.task} to {self._describe_package()}"
        )

    def _change(self, context: CommandContext) -> None:
        new, squadron = self.new, self.new.squadron
        if new.task not in tasks_against(self.package.target, self.coalition):
            raise InvalidCommandError(f"{new.task} isn't possible at this target.")
        if squadron not in capable_squadrons(
            self.coalition, new.task, squadron.aircraft
        ):
            raise InvalidCommandError(f"{squadron} can't fly {new.task} at the moment.")
        largest = largest_flight(squadron)
        if not 1 <= new.size <= largest:
            raise InvalidCommandError(f"{squadron} can send 1 to {largest} aircraft.")
        if new.divert is not None and new.divert not in divert_fields_for(
            self.coalition, squadron.aircraft
        ):
            raise InvalidCommandError("This aircraft can't land there.")
        name = check_name(new.custom_name, "flight")
        loadout = None
        if new.loadout is not None:
            for candidate in Loadout.iter_for_aircraft(squadron.aircraft):
                if candidate.name == new.loadout:
                    loadout = candidate
                    break
            else:
                raise InvalidCommandError("That loadout no longer exists.")

        if not squadron.can_be_fuelled(new.size):
            left = Depot(squadron.location).sorties_left(squadron)
            raise InvalidCommandError(
                f"{squadron.location.name} only has fuel for {left} more of these "
                "aircraft this turn. Send supplies there, or use another squadron."
            )

        settings = self.coalition.game.settings
        flight = Flight(
            self.package,
            squadron,
            new.size,
            new.task,
            # Decided below, once it is known whether a player flies in it.
            StartType.COLD,
            new.divert,
            custom_name=name,
        )
        for member in flight.iter_members():
            apply_default_player_laser_code(
                member, settings, self.coalition.laser_code_registry
            )
            if loadout is not None:
                member.loadout = loadout_from_stock(flight, loadout)
        if new.task.is_air_to_ground or new.task.is_air_to_air:
            depot = Depot(squadron.location)
            missing = depot.missing_for(flight_needs(flight, depot.counted))
            if missing is None and loadout is None and depot.left_unarmed(flight):
                missing = f"{squadron.location.name} has no weapons left for this."
            if missing:
                flight.return_pilots_and_aircraft()
                raise InvalidCommandError(
                    f"{missing} Choose a lighter loadout, send supplies there, or use "
                    "another squadron."
                )
        flight.start_type = (
            squadron.location.required_aircraft_start_type
            or new.start_type
            or settings.start_type_for(new.task, flight.client_count > 0)
        )
        shared, tot = self.package.waypoints, self.package.time_over_target
        self.package.add_flight(flight)
        try:
            flight.recreate_flight_plan()
            refresh_tot(self.package, context.now)
        except Exception as ex:
            self.package.remove_flight(flight)
            self.package.waypoints = shared
            self.package.time_over_target = tot
            logging.exception("Could not %s", self.describe())
            reason = f" {ex}" if isinstance(ex, PlanningError) else ""
            raise InvalidCommandError(f"That can't be planned.{reason}") from ex
        self.flight = flight
        context.events.new_flight(flight)


@dataclass(frozen=True)
class AutoFlight:
    task: FlightType
    size: int
    aircraft: AircraftType | None = None


class FillPackage(AtoCommand):
    """Chooses the squadrons for an empty package."""

    def __init__(
        self, coalition: Coalition, package: Package, flights: Sequence[AutoFlight]
    ) -> None:
        super().__init__(coalition, package)
        self.flights = flights

    def describe(self) -> str:
        return f"fill the package for {self.package.target.name}"

    def _change(self, context: CommandContext) -> None:
        if self.package.flights:
            raise InvalidCommandError("This package already has flights.")
        self._check()
        game = self.coalition.game
        proposal = ProposedMission(
            self.package.target,
            [
                ProposedFlight(f.task, f.size, preferred_type=f.aircraft)
                for f in self.flights
            ],
            asap=True,
        )
        fulfiller = PackageFulfiller(
            self.coalition, game.theater, game.db.flights, game.settings
        )
        known = set(game.db.flights.objects)
        with MultiEventTracer() as tracer:
            try:
                planned = fulfiller.plan_mission(
                    proposal, 1, context.now, tracer, ignore_range=True
                )
            except Exception as ex:
                # Give back what the flights planned so far had claimed.
                for ident in set(game.db.flights.objects) - known:
                    flight = game.db.flights.get(ident)
                    flight.package.remove_flight(flight)
                logging.exception("Could not %s", self.describe())
                reason = f" {ex}" if isinstance(ex, PlanningError) else ""
                raise InvalidCommandError(f"That can't be planned.{reason}") from ex
        if planned is None:
            raise InvalidCommandError(
                "There aren't enough aircraft, pilots or fuel for that package."
            )
        # Kept as the same package, which others may be looking at.
        for flight in planned.flights:
            flight.package = self.package
            self.package.flights.append(flight)
            context.events.new_flight(flight)
        self.package.waypoints = planned.waypoints
        self.package.set_tot_asap(context.now)

    def _check(self) -> None:
        if not self.flights:
            raise InvalidCommandError("Choose at least one flight.")
        primary, *support = self.flights
        possible = tasks_against(self.package.target, self.coalition)
        if primary.task not in PRIMARY_TASKS or primary.task not in possible:
            raise InvalidCommandError(f"{primary.task} isn't possible at this target.")
        for flight in support:
            if flight.task not in SUPPORT_TASKS or (
                primary.task is FlightType.CAS and flight.task in NOT_WITH_CAS
            ):
                raise InvalidCommandError(
                    f"{flight.task} can't be added to a {primary.task} package."
                )
        for flight in self.flights:
            if not 1 <= flight.size <= MAX_FLIGHT_SIZE:
                raise InvalidCommandError(
                    f"A flight has 1 to {MAX_FLIGHT_SIZE} aircraft."
                )
