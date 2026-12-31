"""Flights that stay somewhere for a while: to watch, to listen, to guard or to hunt."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import timedelta
from typing import Any, TYPE_CHECKING, Type

from dcs import Point
from shapely.geometry import Point as ShapelyPoint
from shapely.geometry.base import BaseGeometry

from game.ato.flighttype import FlightType
from game.intel.photos import ELINT_RANGE, SURVEILLANCE_RANGE
from game.intel.searcharea import SearchArea
from game.theater import FrontLine, MissionTarget
from game.utils import Distance, Heading, Speed, knots, meters, nautical_miles
from .ibuilder import IBuilder
from .patrolling import PatrollingFlightPlan, PatrollingLayout
from .planningerror import PlanningError
from .waypointbuilder import WaypointBuilder

if TYPE_CHECKING:
    from game.ato.flight import Flight
    from game.coalition import Coalition
    from game.transfers import Convoy

#: How far a fighter stays from what it protects, towards the enemy.
HVA_CAP_DISTANCE = nautical_miles(25)
#: How far from its base a flight on alert patrols until it is sent somewhere.
INTERCEPT_DISTANCE = nautical_miles(15)
KILLBOX_RADIUS = nautical_miles(10)
#: How long a convoy is escorted at most, and how fast it drives.
CONVOY_SPEED = knots(25)
#: Listening flights stay this far outside the reach of known air defenses.
STANDOFF = nautical_miles(10)


def _orbit_of(flight: Flight) -> Point:
    layout = flight.flight_plan.layout
    assert isinstance(layout, PatrollingLayout)
    return layout.patrol_start.position.midpoint(layout.patrol_end.position)


def flight_to_protect(coalition: Coalition, near: Point) -> Flight | None:
    """The nearest AWACS or tanker that has an orbit."""
    flights = [
        flight
        for package in coalition.ato.packages
        for flight in package.flights
        if flight.flight_type in {FlightType.AEWC, FlightType.REFUELING}
        and isinstance(flight.flight_plan, PatrollingFlightPlan)
    ]
    if not flights:
        return None
    return min(flights, key=lambda f: near.distance_to_point(_orbit_of(f)))


class OnStationFlightPlan(PatrollingFlightPlan[PatrollingLayout], ABC):
    """A racetrack or orbit that begins at the time over target."""

    @property
    def patrol_speed(self) -> Speed:
        altitude = self.layout.patrol_start.alt
        return self.flight.unit_type.preferred_patrol_speed(altitude)

    @property
    def patrol_duration(self) -> timedelta:
        return timedelta(minutes=45)

    @property
    def engagement_distance(self) -> Distance:
        return meters(0)


class ElintFlightPlan(OnStationFlightPlan):
    @staticmethod
    def builder_type() -> Type[ElintBuilder]:
        return ElintBuilder

    @property
    def patrol_duration(self) -> timedelta:
        return timedelta(hours=1)


class SurveillanceFlightPlan(OnStationFlightPlan):
    @staticmethod
    def builder_type() -> Type[SurveillanceBuilder]:
        return SurveillanceBuilder

    @property
    def patrol_duration(self) -> timedelta:
        return timedelta(hours=1)


class KillboxFlightPlan(OnStationFlightPlan):
    """Hunts vehicles around the target, or in the area that something is hidden in."""

    @staticmethod
    def builder_type() -> Type[KillboxBuilder]:
        return KillboxBuilder

    @property
    def engagement_distance(self) -> Distance:
        return killbox_radius(self.flight.package.target)


class FacFlightPlan(OnStationFlightPlan):
    """Finds and marks targets for others."""

    @staticmethod
    def builder_type() -> Type[FacBuilder]:
        return FacBuilder

    @property
    def patrol_duration(self) -> timedelta:
        return self.flight.coalition.doctrine.cas_duration


class _CapFlightPlan(OnStationFlightPlan, ABC):
    @property
    def patrol_duration(self) -> timedelta:
        return self.flight.coalition.game.settings.desired_barcap_mission_duration

    @property
    def engagement_distance(self) -> Distance:
        return self.flight.coalition.doctrine.cap_engagement_range


class HvaCapFlightPlan(_CapFlightPlan):
    @staticmethod
    def builder_type() -> Type[HvaCapBuilder]:
        return HvaCapBuilder


class InterceptFlightPlan(_CapFlightPlan):
    @staticmethod
    def builder_type() -> Type[InterceptBuilder]:
        return InterceptBuilder


class ConvoyEscortFlightPlan(OnStationFlightPlan):
    @staticmethod
    def builder_type() -> Type[ConvoyEscortBuilder]:
        return ConvoyEscortBuilder

    @property
    def engagement_distance(self) -> Distance:
        return nautical_miles(8)


def killbox_radius(target: MissionTarget) -> Distance:
    if isinstance(target, SearchArea):
        return meters(target.radius)
    return KILLBOX_RADIUS


class OnStationBuilder(IBuilder[Any, PatrollingLayout], ABC):
    """Builds the way to and from the station that a subclass chooses."""

    plan_type: Type[OnStationFlightPlan]
    #: True for flights that have to see the ground.
    looks_down = False

    @abstractmethod
    def station(self) -> tuple[Point, Point]:
        """Where the racetrack begins and ends."""

    def layout(self) -> PatrollingLayout:
        start_pos, end_pos = self.station()
        builder = WaypointBuilder(self.flight)
        agl = self.flight.is_helo
        cruise = builder.get_cruise_altitude if agl else builder.get_patrol_altitude
        altitude = builder.get_combat_altitude if self.looks_down or agl else cruise
        start, end = builder.race_track(start_pos, end_pos, altitude)
        if agl:
            start.alt_type = end.alt_type = "RADIO"
        return PatrollingLayout(
            departure=builder.takeoff(self.flight.departure),
            nav_to=builder.nav_path(
                self.flight.departure.position, start.position, cruise, agl
            ),
            nav_from=builder.nav_path(
                end.position, self.flight.arrival.position, cruise, agl
            ),
            patrol_start=start,
            patrol_end=end,
            arrival=builder.land(self.flight.arrival),
            divert=builder.divert(self.flight.divert),
            bullseye=builder.bullseye(),
            custom_waypoints=list(),
        )

    def build(self, dump_debug_info: bool = False) -> OnStationFlightPlan:
        return self.plan_type(self.flight, self.layout())

    # Helpers ---------------------------------------------------------------------

    @property
    def target_position(self) -> Point:
        return self.package.target.position

    def _towards_home(self, point: Point) -> Heading:
        return Heading.from_degrees(
            point.heading_between_point(self.flight.departure.position)
        )

    def _away_from_threats(
        self,
        point: Point,
        buffer: Distance,
        threats: BaseGeometry,
        step: Distance = nautical_miles(5),
    ) -> Point:
        """The first place on the way home that is outside known threats."""
        if threats.is_empty:
            return point
        home = self.flight.departure.position
        heading = self._towards_home(point)
        total = point.distance_to_point(home)
        travelled = 0.0
        while travelled < total:
            candidate = point.point_from_heading(heading.degrees, travelled)
            if threats.distance(ShapelyPoint(candidate.x, candidate.y)) >= (
                buffer.meters
            ):
                return candidate
            travelled += step.meters
        return home

    def _across(self, center: Point, length: Distance) -> tuple[Point, Point]:
        """A racetrack at right angles to the way home."""
        heading = self._towards_home(center)
        half = length.meters / 2
        return (
            center.point_from_heading(heading.left.degrees, half),
            center.point_from_heading(heading.right.degrees, half),
        )


class ElintBuilder(OnStationBuilder):
    plan_type = ElintFlightPlan

    def station(self) -> tuple[Point, Point]:
        # Out of reach of fighters too, if it still hears something from there.
        zones = self.threat_zones
        for threats in (zones.all, zones.air_defenses):
            center = self._away_from_threats(self.target_position, STANDOFF, threats)
            if center.distance_to_point(self.target_position) <= ELINT_RANGE.meters:
                return self._across(center, nautical_miles(30))
        raise PlanningError(
            "Known air defenses keep a listening aircraft too far away from there."
        )


class SurveillanceBuilder(OnStationBuilder):
    plan_type = SurveillanceFlightPlan
    looks_down = True

    def station(self) -> tuple[Point, Point]:
        # Close enough for the camera, and no closer than necessary.
        distance = SURVEILLANCE_RANGE * (0.3 if self.flight.is_helo else 0.5)
        away = self._towards_home(self.target_position)
        center = self.target_position.point_from_heading(away.degrees, distance.meters)
        length = nautical_miles(3 if self.flight.is_helo else 8)
        return self._across(center, length)


class KillboxBuilder(OnStationBuilder):
    plan_type = KillboxFlightPlan
    looks_down = True

    def station(self) -> tuple[Point, Point]:
        return self._across(
            self.target_position, killbox_radius(self.flight.package.target)
        )


class FacBuilder(OnStationBuilder):
    plan_type = FacFlightPlan
    looks_down = True

    def station(self) -> tuple[Point, Point]:
        # Over friendly troops, looking across the front line.
        target = self.package.target
        distance = nautical_miles(2 if self.flight.is_helo else 4)
        if isinstance(target, FrontLine):
            back = target.blue_forward_heading
            back = back.opposite if self.is_player.is_blue else back
        else:
            back = self._towards_home(target.position)
        center = target.position.point_from_heading(back.degrees, distance.meters)
        length = nautical_miles(3 if self.flight.is_helo else 8).meters / 2
        return (
            center.point_from_heading(back.left.degrees, length),
            center.point_from_heading(back.right.degrees, length),
        )


class HvaCapBuilder(OnStationBuilder):
    plan_type = HvaCapFlightPlan

    def station(self) -> tuple[Point, Point]:
        protected = self._protected_position()
        threat = self.threat_zones.closest_boundary(protected)
        towards = Heading.from_degrees(protected.heading_between_point(threat))
        room = self.threat_zones.distance_to_threat(protected)
        distance = min(HVA_CAP_DISTANCE.meters, room.meters / 2)
        if self.threat_zones.threatened(protected):
            distance = 0
        center = protected.point_from_heading(towards.degrees, distance)
        half = nautical_miles(10).meters
        return (
            center.point_from_heading(towards.left.degrees, half),
            center.point_from_heading(towards.right.degrees, half),
        )

    def _protected_position(self) -> Point:
        """The orbit of the nearest AWACS or tanker, or else the target itself."""
        flight = flight_to_protect(self.coalition, self.target_position)
        return self.target_position if flight is None else _orbit_of(flight)


class InterceptBuilder(OnStationBuilder):
    plan_type = InterceptFlightPlan

    def station(self) -> tuple[Point, Point]:
        base = self.target_position
        threat = self.threat_zones.closest_boundary(base)
        towards = Heading.from_degrees(base.heading_between_point(threat))
        center = base.point_from_heading(towards.degrees, INTERCEPT_DISTANCE.meters)
        half = nautical_miles(8).meters
        return (
            center.point_from_heading(towards.left.degrees, half),
            center.point_from_heading(towards.right.degrees, half),
        )


class ConvoyEscortBuilder(OnStationBuilder):
    plan_type = ConvoyEscortFlightPlan
    looks_down = True

    def station(self) -> tuple[Point, Point]:
        from game.transfers import Convoy

        convoy = self.package.target
        if not isinstance(convoy, Convoy):
            raise PlanningError("Only convoys can be escorted.")
        return convoy.route_start, self._reached_by(convoy)

    @staticmethod
    def _reached_by(convoy: Convoy) -> Point:
        """Where the convoy gets to while it is escorted, along its road."""
        left = CONVOY_SPEED.meters_per_second * timedelta(minutes=45).total_seconds()
        route = list(convoy.origin.convoy_route_to(convoy.destination))
        for a, b in zip(route, route[1:]):
            length = a.distance_to_point(b)
            if length >= left:
                return a.point_from_heading(a.heading_between_point(b), left)
            left -= length
        return route[-1]
