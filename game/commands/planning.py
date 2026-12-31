"""Building and changing packages and flights."""

from __future__ import annotations

import logging
from abc import abstractmethod
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from copy import copy
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from dcs import Point

from game.ato import Flight, Package
from game.ato.airtaaskingorder import AirTaskingOrder
from game.ato.flightplans.planningerror import PlanningError
from game.ato.flightstate import InFlight
from game.ato.flightwaypoint import FlightWaypoint
from game.ato.flightwaypointtype import FlightWaypointType
from game.logistics.depot import Depot, flight_needs
from game.logistics.stock import Stock
from game.viewer import Permission
from game.sim.gameupdateevents import GameUpdateEvents
from game.theater import ControlPoint, Player
from .command import Command, CommandContext
from .errors import InvalidCommandError

if TYPE_CHECKING:
    from game.coalition import Coalition

# Target *points* are the exact location of a unit, whereas the target area is only the
# center of the objective. Allow moving the latter since its exact location isn't very
# important.
#
# Landing, and divert should be changed in the flight settings UI, takeoff cannot be
# changed because that's where the plane is.
#
# Moving the bullseye reference only makes it wrong.
FIXED_WAYPOINTS = frozenset(
    {
        FlightWaypointType.BULLSEYE,
        FlightWaypointType.DIVERT,
        FlightWaypointType.LANDING_POINT,
        FlightWaypointType.TAKEOFF,
        FlightWaypointType.TARGET_POINT,
    }
)


def refresh_tot(package: Package, now: datetime) -> None:
    if package.auto_asap:
        package.set_tot_asap(now)


@contextmanager
def announced_packages(
    coalition: Coalition, events: GameUpdateEvents
) -> Iterator[None]:
    """Announces packages and flights that are added or removed meanwhile."""
    packages_before = {p.id: p for p in coalition.ato.packages}
    flights_before = {f.id: f for p in packages_before.values() for f in p.flights}
    yield
    packages_after = {p.id: p for p in coalition.ato.packages}
    flights_after = {f.id: f for p in packages_after.values() for f in p.flights}
    for flight_id, flight in flights_before.items():
        if flight_id not in flights_after:
            events.delete_flight(flight)
    for flight_id, flight in flights_after.items():
        if flight_id not in flights_before:
            events.new_flight(flight)
    for package_id in packages_before.keys() ^ packages_after.keys():
        package = packages_after.get(package_id) or packages_before[package_id]
        events.update_package(package, coalition.player)


class PackageCommand(Command):
    permission = Permission.PLAN_MISSIONS

    def __init__(self, package: Package) -> None:
        self.package = package
        # Remembered now because deleting the package empties it.
        self._side = package.flights[0].squadron.player if package.flights else None

    @property
    def side(self) -> Player | None:
        # An empty package isn't anybody's yet.
        return self._side


class AddFlight(PackageCommand):
    """Adds a flight to a package.

    The flight has no flight plan yet, so this doesn't update the time over target.
    """

    def __init__(self, package: Package, flight: Flight) -> None:
        super().__init__(package)
        self.flight = flight

    @property
    def side(self) -> Player | None:
        side = self.flight.squadron.player
        if self._side is not None and self._side is not side:
            return None
        return side

    def describe(self) -> str:
        return f"add {self.flight} to package"

    def _apply(self, context: CommandContext) -> None:
        self.package.add_flight(self.flight)


class RemoveFlight(PackageCommand):
    """Removes a flight as if it had never been planned."""

    def __init__(self, flight: Flight) -> None:
        super().__init__(flight.package)
        self.flight = flight

    @property
    def side(self) -> Player:
        return self.flight.squadron.player

    @property
    def target_id(self) -> UUID:
        return self.flight.id

    def describe(self) -> str:
        return f"cancel {self.flight}"

    def _apply(self, context: CommandContext) -> None:
        context.events.delete_flight(self.flight)
        self.package.remove_flight(self.flight)
        refresh_tot(self.package, context.now)


class AbortFlight(RemoveFlight):
    """Orders a flight that has already started to return home."""

    def describe(self) -> str:
        return f"abort {self.flight}"

    def _apply(self, context: CommandContext) -> None:
        self.flight.abort()
        context.events.update_flight(self.flight)


class AddPackage(PackageCommand):
    def __init__(self, ato: AirTaskingOrder, package: Package) -> None:
        super().__init__(package)
        self.ato = ato

    def describe(self) -> str:
        return f"plan {self.package.package_description} {self.package.target.name}"

    def _apply(self, context: CommandContext) -> None:
        self.ato.add_package(self.package)


class DeletePackage(PackageCommand):
    """Removes a package none of whose flights have started."""

    def __init__(self, ato: AirTaskingOrder, package: Package) -> None:
        super().__init__(package)
        self.ato = ato

    def describe(self) -> str:
        return f"cancel {self.package.package_description} {self.package.target.name}"

    def _apply(self, context: CommandContext) -> None:
        if not all(f.state.cancelable for f in self.package.flights):
            raise InvalidCommandError("Part of this package has already started.")
        context.events.delete_flights_in_package(self.package)
        self.ato.remove_package(self.package)


class SetPackageTot(PackageCommand):
    def __init__(self, package: Package, tot: datetime) -> None:
        super().__init__(package)
        self.tot = tot

    def describe(self) -> str:
        return f"set time over target of {self.package.package_description}"

    def _apply(self, context: CommandContext) -> None:
        self.package.time_over_target = self.tot
        refresh_tot(self.package, context.now)


class SetPackageAsap(PackageCommand):
    def __init__(self, package: Package, asap: bool) -> None:
        super().__init__(package)
        self.asap = asap

    def describe(self) -> str:
        return f"set ASAP of {self.package.package_description}"

    def _apply(self, context: CommandContext) -> None:
        self.package.auto_asap = self.asap
        refresh_tot(self.package, context.now)


class MoveWaypoint(PackageCommand):
    def __init__(self, flight: Flight, index: int, position: Point) -> None:
        """Index 0 is the takeoff point, which can't be moved."""
        super().__init__(flight.package)
        self.flight = flight
        self.index = index
        self.position = position

    @property
    def side(self) -> Player:
        return self.flight.squadron.player

    @property
    def target_id(self) -> UUID:
        return self.flight.id

    def describe(self) -> str:
        return f"move waypoint {self.index} of {self.flight}"

    def _apply(self, context: CommandContext) -> None:
        waypoints = self.flight.flight_plan.waypoints
        if self.index == 0:
            raise InvalidCommandError("The takeoff point can't be moved.")
        if not 0 < self.index <= len(waypoints):
            raise InvalidCommandError("That waypoint no longer exists.")
        waypoint = waypoints[self.index - 1]
        if waypoint.waypoint_type in FIXED_WAYPOINTS:
            raise InvalidCommandError("That waypoint can't be moved.")

        shared = copy(self.package.waypoints)
        tot = self.package.time_over_target
        before = [
            (w, w.position)
            for f in self.package.flights
            for w in f.flight_plan.iter_waypoints()
        ]
        try:
            waypoint.position = self.position
            _sync_package_waypoints(waypoint, self.flight, context.events)
            refresh_tot(self.package, context.now)
            # Everyone's map needs these, so find out now if they can't be worked out.
            for w in waypoints:
                self.flight.flight_plan.tot_for_waypoint(w)
        except Exception as ex:
            for w, position in before:
                w.position = position
            self.package.waypoints = shared
            self.package.time_over_target = tot
            logging.exception("Could not %s", self.describe())
            raise InvalidCommandError("The flight can't be routed there.") from ex
        context.events.update_flight(self.flight)


def _sync_package_waypoints(
    waypoint: FlightWaypoint, flight: Flight, events: GameUpdateEvents
) -> None:
    """Moves the whole package's shared waypoints with those of its primary flight."""
    wpts = flight.package.waypoints
    if flight is not flight.package.primary_flight or not wpts:
        return
    if waypoint.waypoint_type is FlightWaypointType.JOIN:
        wpts.join = waypoint.position
    elif waypoint.waypoint_type is FlightWaypointType.SPLIT:
        wpts.split = waypoint.position
    elif waypoint.waypoint_type is FlightWaypointType.REFUEL:
        wpts.refuel = waypoint.position
    elif "INGRESS" in waypoint.waypoint_type.name:
        wpts.ingress = waypoint.position
        wpts.initial = wpts.get_initial_point(
            waypoint.position, flight.package.target.position
        )
    else:
        return
    for f in flight.package.flights:
        if f is flight:
            continue
        for wpt in f.flight_plan.iter_waypoints():
            if wpt.waypoint_type == waypoint.waypoint_type or (
                "INGRESS" in wpt.waypoint_type.name
                and "INGRESS" in waypoint.waypoint_type.name
            ):
                wpt.position = waypoint.position.new_in_same_map(
                    waypoint.position.x, waypoint.position.y
                )
                events.update_flight(f)
                break


class AtoCommand(PackageCommand):
    """Changes which flights and packages a side has.

    Unlike the commands above, which the Qt models wrap, these look after everything
    themselves, including announcing the change.
    """

    def __init__(self, coalition: Coalition, package: Package) -> None:
        super().__init__(package)
        self.coalition = coalition

    @property
    def side(self) -> Player:
        return self.coalition.player

    @property
    def target_id(self) -> UUID | None:
        return self.package.id

    def _apply(self, context: CommandContext) -> None:
        if self.package not in self.coalition.ato.packages:
            raise InvalidCommandError("That package hasn't been saved yet.")
        self._change(context)
        context.events.update_package(self.package, self.side)
        context.game.compute_unculled_zones(context.events)

    @abstractmethod
    def _change(self, context: CommandContext) -> None: ...

    def _cancel_or_abort(self, flights: list[Flight], context: CommandContext) -> None:
        # Flights that were shot down or have landed can't be ordered home.
        flights = [
            f for f in flights if f.state.cancelable or isinstance(f.state, InFlight)
        ]
        if not flights:
            raise InvalidCommandError("It's too late to cancel that.")
        for flight in flights:
            if flight.state.cancelable:
                context.events.delete_flight(flight)
                self.package.remove_flight(flight)
            else:
                flight.abort()
                context.events.update_flight(flight)

    def _describe_package(self) -> str:
        return f"{self.package.package_description} {self.package.target.name}"


class CancelPackage(AtoCommand):
    """Removes a package, or orders it home if any of it has already started."""

    def describe(self) -> str:
        return f"cancel {self._describe_package()}"

    def _change(self, context: CommandContext) -> None:
        if all(f.state.cancelable for f in self.package.flights):
            context.events.delete_flights_in_package(self.package)
            self.coalition.ato.remove_package(self.package)
            return
        # The TOT stays, because the flights that are left are already on their way.
        self._cancel_or_abort(self.package.flights, context)


class CancelFlight(AtoCommand):
    """Removes a flight, or orders it home if it has already started."""

    def __init__(self, flight: Flight) -> None:
        super().__init__(flight.coalition, flight.package)
        self.flight = flight

    @property
    def target_id(self) -> UUID:
        return self.flight.id

    def describe(self) -> str:
        return f"cancel {self.flight}"

    def _change(self, context: CommandContext) -> None:
        self._cancel_or_abort([self.flight], context)
        if self.flight not in self.package.flights:
            refresh_tot(self.package, context.now)


def check_supplies_for(flights: Iterable[Flight]) -> None:
    """Raises an error unless their bases can send out the same flights once more."""
    needs: dict[ControlPoint, Stock] = {}
    for flight in flights:
        base = flight.departure
        needed = flight_needs(flight, Depot(base).counted)
        needs[base] = needs.get(base, Stock()) + needed
    for base, needed in needs.items():
        if missing := Depot(base).missing_for(needed):
            raise InvalidCommandError(missing)


class ClonePackage(AtoCommand):
    clone: Package

    def describe(self) -> str:
        return f"clone {self._describe_package()}"

    def _change(self, context: CommandContext) -> None:
        check_supplies_for(self.package.flights)
        try:
            self.clone = Package.clone_package(self.package)
        except ValueError as ex:
            raise InvalidCommandError(
                f"There aren't enough aircraft to clone this package. {ex}"
            ) from ex
        except PlanningError as ex:
            raise InvalidCommandError(f"The package can't be cloned. {ex}") from ex
        self.coalition.ato.add_package(self.clone)
        context.events.update_package(self.clone, self.side)
        for flight in self.clone.flights:
            context.events.new_flight(flight)


class CloneFlight(AtoCommand):
    clone: Flight

    def __init__(self, flight: Flight) -> None:
        super().__init__(flight.coalition, flight.package)
        self.flight = flight

    @property
    def target_id(self) -> UUID:
        return self.flight.id

    def describe(self) -> str:
        return f"clone {self.flight}"

    def _change(self, context: CommandContext) -> None:
        check_supplies_for([self.flight])
        try:
            self.clone = Flight.clone_flight(self.flight)
        except ValueError as ex:
            raise InvalidCommandError(
                f"There aren't enough aircraft to clone this flight. {ex}"
            ) from ex
        try:
            # Before it is added, or somebody loading the map could plan it as well.
            self.clone.copy_flight_plan(self.flight)
        except Exception as ex:
            self.clone.return_pilots_and_aircraft()
            # Not only PlanningError. An escort can't be planned, for example, once the
            # flight that it escorts was ordered home.
            logging.exception("Could not %s", self.describe())
            reason = f" {ex}" if isinstance(ex, PlanningError) else ""
            raise InvalidCommandError(f"The flight can't be cloned.{reason}") from ex
        self.package.add_flight(self.clone)
        context.events.new_flight(self.clone)
