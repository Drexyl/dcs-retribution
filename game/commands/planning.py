"""Building and changing packages and flights."""

from __future__ import annotations

import logging
from copy import copy
from datetime import datetime
from uuid import UUID

from dcs import Point

from game.ato import Flight, Package
from game.ato.airtaaskingorder import AirTaskingOrder
from game.ato.flightwaypoint import FlightWaypoint
from game.ato.flightwaypointtype import FlightWaypointType
from game.viewer import Permission
from game.sim.gameupdateevents import GameUpdateEvents
from game.theater import Player
from .command import Command, CommandContext
from .errors import InvalidCommandError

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
