from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Type

from dcs import Point
from dcs.planes import AJS37

from game.intel.knowledge import known_name
from game.intel.photos import camera_range
from game.intel.searcharea import SearchArea
from game.utils import Heading, feet, meters, nautical_miles, pairwise
from .formationattack import (
    FormationAttackBuilder,
    FormationAttackFlightPlan,
    FormationAttackLayout,
)
from .uizonedisplay import UiZone, UiZoneDisplay
from .waypointbuilder import WaypointBuilder
from ..flightwaypoint import FlightWaypoint
from ..flightwaypointtype import FlightWaypointType

#: Neighbouring legs of a search overlap by this much of what the camera covers.
OVERLAP = 0.1
#: More legs than this keep the flight over enemy land for too long.
MAX_LEGS = 3
#: Helicopters look at the target from here instead of flying over it.
HELICOPTER_STANDOFF = nautical_miles(1.5)


class ReconFlightPlan(FormationAttackFlightPlan, UiZoneDisplay):
    """Flies over the target, or up and down an area, with the camera on."""

    @staticmethod
    def builder_type() -> Type[Builder]:
        return Builder

    @property
    def target_area_waypoint(self) -> FlightWaypoint:
        # A search begins at the edge of the area. All times are worked out from here.
        return FlightWaypoint(
            "TARGET AREA",
            FlightWaypointType.TARGET_GROUP_LOC,
            self.tot_waypoint.position,
            feet(0),
            "RADIO",
        )

    @property
    def _time_on_run(self) -> timedelta:
        return sum(
            (
                self.total_time_between_waypoints(a, b)
                for a, b in pairwise(self.layout.targets)
            ),
            start=timedelta(),
        )

    @property
    def split_time(self) -> datetime:
        return (
            self.tot
            + self._time_on_run
            + self.total_time_between_waypoints(
                self.layout.targets[-1], self.layout.split
            )
        )

    def tot_for_waypoint(self, waypoint: FlightWaypoint) -> datetime | None:
        if waypoint in self.layout.targets:
            time = self.tot
            for a, b in pairwise(self.layout.targets):
                if a == waypoint:
                    break
                time += self.total_time_between_waypoints(a, b)
            return time
        return super().tot_for_waypoint(waypoint)

    def ui_zone(self) -> UiZone:
        return UiZone(
            [w.position for w in self.layout.targets],
            camera_range(self.flight.is_helo),
        )


def search_legs(
    center: Point,
    radius: float,
    approach: Heading,
    reach: float,
    max_legs: int = MAX_LEGS,
    begin: float = math.inf,
) -> list[tuple[Point, Point]]:
    """Parallel legs that bring a camera past everything in a circle.

    `reach` is how far the camera sees to either side. No leg begins further from the
    center than `begin`, measured along the approach.
    """
    legs = min(max_legs, max(1, math.ceil(radius / (reach * (1 - OVERLAP)))))
    width = 2 * radius / legs
    points = []
    for i in range(legs):
        offset = -radius + (i + 0.5) * width
        # The circle is longest at the inner edge of the strip.
        inner = max(0.0, abs(offset) - width / 2)
        half = math.sqrt(radius**2 - inner**2)
        middle = center.point_from_heading(approach.right.degrees, offset)
        start = middle.point_from_heading(approach.opposite.degrees, min(half, begin))
        end = middle.point_from_heading(approach.degrees, half)
        points.append((start, end) if i % 2 == 0 else (end, start))
    return points


class Builder(FormationAttackBuilder[ReconFlightPlan, FormationAttackLayout]):
    def layout(self) -> FormationAttackLayout:
        layout = self._build(FlightWaypointType.INGRESS_RECON)
        layout.targets = self._photo_run(layout.ingress.position)
        return layout

    def _photo_run(self, ingress: Point) -> list[FlightWaypoint]:
        builder = WaypointBuilder(self.flight)
        target = self.package.target
        approach = Heading.from_degrees(ingress.heading_between_point(target.position))
        if isinstance(target, SearchArea):
            reach = camera_range(self.flight.is_helo).meters
            legs = search_legs(
                target.position,
                target.radius,
                approach,
                reach,
                # The Viggen can't have many waypoints. See WaypointGenerator.
                1 if self.flight.unit_type.dcs_unit_type is AJS37 else MAX_LEGS,
                # The ingress may be inside the area. Nobody has to turn back there:
                # the camera sees as far behind the first point as to the sides.
                ingress.distance_to_point(target.position),
            )
            points = [p for leg in legs for p in leg]
            return [
                builder.photo_point(p, f"SEARCH {i}")
                for i, p in enumerate(points, start=1)
            ]
        position = target.position
        if self.flight.is_helo:
            distance = min(
                HELICOPTER_STANDOFF, meters(ingress.distance_to_point(position))
            )
            position = position.point_from_heading(
                approach.opposite.degrees, distance.meters
            )
        name = known_name(self.coalition, target)
        return [builder.photo_point(position, f"PHOTO {name}")]

    def build(self, dump_debug_info: bool = False) -> ReconFlightPlan:
        return ReconFlightPlan(self.flight, self.layout())
