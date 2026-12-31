"""Flights that land somewhere to pick up or drop people, and come back."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Any, TYPE_CHECKING, Type

from game.theater import ControlPoint, FrontLine
from game.theater.missiontarget import MissionTarget
from game.utils import Distance, Heading, meters, nautical_miles
from .ibuilder import IBuilder
from .planningerror import PlanningError
from .standard import StandardFlightPlan, StandardLayout
from .uizonedisplay import UiZone, UiZoneDisplay
from .waypointbuilder import WaypointBuilder

if TYPE_CHECKING:
    from dcs.mapping import Point
    from ..flightwaypoint import FlightWaypoint

#: How far behind the front line the wounded wait.
AID_STATION_DISTANCE = nautical_miles(3)
#: How far from its target a team is dropped. They walk the rest.
DROP_DISTANCE = nautical_miles(2)


@dataclass
class LandingMissionLayout(StandardLayout):
    landing_zone: FlightWaypoint

    def iter_waypoints(self) -> Iterator[FlightWaypoint]:
        yield self.departure
        yield from self.nav_to
        yield self.landing_zone
        yield from self.nav_from
        yield self.arrival
        if self.divert is not None:
            yield self.divert
        yield self.bullseye
        yield from self.custom_waypoints


class LandingMissionFlightPlan(StandardFlightPlan[LandingMissionLayout], UiZoneDisplay):
    #: The mission counts if the flight stops within this distance.
    ZONE_RADIUS = meters(1000)

    @property
    def tot_waypoint(self) -> FlightWaypoint:
        return self.layout.landing_zone

    def tot_for_waypoint(self, waypoint: FlightWaypoint) -> datetime | None:
        # Like transports, they don't have to be there at an exact time.
        return None

    def depart_time_for_waypoint(self, waypoint: FlightWaypoint) -> datetime | None:
        return None

    @property
    def mission_begin_on_station_time(self) -> datetime | None:
        return None

    @property
    def mission_departure_time(self) -> datetime:
        return self.package.time_over_target

    def escorted_waypoints(self) -> Iterator[FlightWaypoint]:
        # The bases too: over short distances there is nothing else on the way.
        yield self.layout.departure
        yield from self.layout.nav_to
        yield self.layout.landing_zone
        yield from self.layout.nav_from
        yield self.layout.arrival

    def ui_zone(self) -> UiZone:
        return UiZone([self.layout.landing_zone.position], self.ZONE_RADIUS)


class MedevacFlightPlan(LandingMissionFlightPlan):
    @staticmethod
    def builder_type() -> Type[MedevacBuilder]:
        return MedevacBuilder


class SpecialForcesFlightPlan(LandingMissionFlightPlan):
    @staticmethod
    def builder_type() -> Type[SpecialForcesBuilder]:
        return SpecialForcesBuilder


class RunwayRepairFlightPlan(LandingMissionFlightPlan):
    #: Anywhere on the airfield will do.
    ZONE_RADIUS = meters(4000)

    @staticmethod
    def builder_type() -> Type[RunwayRepairBuilder]:
        return RunwayRepairBuilder


class LandingMissionBuilder(IBuilder[Any, LandingMissionLayout], ABC):
    plan_type: Type[LandingMissionFlightPlan]

    @abstractmethod
    def landing_zone(self, builder: WaypointBuilder) -> FlightWaypoint: ...

    def layout(self) -> LandingMissionLayout:
        builder = WaypointBuilder(self.flight)
        altitude, agl = builder.get_cruise_altitude, self.flight.is_helo
        zone = self.landing_zone(builder)
        return LandingMissionLayout(
            departure=builder.takeoff(self.flight.departure),
            nav_to=builder.nav_path(
                self.flight.departure.position, zone.position, altitude, agl
            ),
            landing_zone=zone,
            nav_from=builder.nav_path(
                zone.position, self.flight.arrival.position, altitude, agl
            ),
            arrival=builder.land(self.flight.arrival),
            divert=builder.divert(self.flight.divert),
            bullseye=builder.bullseye(),
            custom_waypoints=list(),
        )

    def build(self, dump_debug_info: bool = False) -> LandingMissionFlightPlan:
        return self.plan_type(self.flight, self.layout())

    def _need_helicopter(self) -> None:
        if not self.flight.is_helo:
            raise PlanningError(
                f"{self.flight.flight_type} needs a helicopter, because it lands in "
                "the field."
            )

    def _field_near(self, center: Point, heading: Heading, distance: Distance) -> Point:
        """Dry land at that distance, as close as possible to that direction."""
        for closer in (1.0, 0.6, 0.3):
            for turn in (0, 30, -30, 60, -60, 90, -90, 135, -135, 180):
                point = center.point_from_heading(
                    (heading.degrees + turn) % 360, distance.meters * closer
                )
                if self.theater.is_on_land(point):
                    return point
        raise PlanningError("There is nowhere to land around there.")


class MedevacBuilder(LandingMissionBuilder):
    plan_type = MedevacFlightPlan

    def landing_zone(self, builder: WaypointBuilder) -> FlightWaypoint:
        self._need_helicopter()
        front = self.package.target
        if not isinstance(front, FrontLine):
            raise PlanningError("The wounded wait behind a front line.")
        back = front.blue_forward_heading
        if self.is_player.is_blue:
            back = back.opposite
        point = self._field_near(front.position, back, AID_STATION_DISTANCE)
        return builder.field_landing(point, "Pick up the wounded", "Aid station")


class SpecialForcesBuilder(LandingMissionBuilder):
    plan_type = SpecialForcesFlightPlan

    def landing_zone(self, builder: WaypointBuilder) -> FlightWaypoint:
        self._need_helicopter()
        target = self.package.target.position
        home = Heading.from_degrees(
            target.heading_between_point(self.flight.departure.position)
        )
        point = self._field_near(target, home, DROP_DISTANCE)
        return builder.field_landing(point, "Drop the team", "Team drop-off")


class RunwayRepairBuilder(LandingMissionBuilder):
    plan_type = RunwayRepairFlightPlan

    def landing_zone(self, builder: WaypointBuilder) -> FlightWaypoint:
        base = self.package.target
        if not isinstance(base, ControlPoint) or base.is_fleet:
            raise PlanningError("Only runways of bases ashore can be repaired.")
        if base is self.flight.departure:
            raise PlanningError("The engineers have to come from another base.")
        if self.flight.is_helo:
            heading = Heading.from_degrees(
                base.position.heading_between_point(self.flight.departure.position)
            )
            point = self._field_near(base.position, heading, meters(1500))
            return builder.field_landing(point, "Unload the engineers", "Engineers")
        # Its own runway is out of action, so aeroplanes drop them with parachutes.
        return builder.airdrop(MissionTarget(base.name, base.position))
