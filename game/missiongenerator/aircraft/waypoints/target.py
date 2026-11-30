from dcs.point import MovingPoint, PointAction

from game.ato.flighttype import FlightType
from .pydcswaypointbuilder import PydcsWaypointBuilder


class TargetBuilder(PydcsWaypointBuilder):
    """Waypoint builder for target waypoint types.

    This handles both precise target locations (TARGET_POINT) and target areas
    (TARGET_GROUP_LOC).
    """

    def build(self) -> MovingPoint:
        waypoint = super().build()
        if (
            self.flight.flight_type is FlightType.AIR_ASSAULT
            and not self.flight.is_helo
        ):
            # Going home is a turn of almost 180 degrees. At a plain turning point the
            # AI starts it early, and may never reach the zone it has to drop in.
            waypoint.action = PointAction.FlyOverPoint
        return waypoint

    def dcs_name_for_waypoint(self) -> str:
        resolved = super().dcs_name_for_waypoint()  # honors custom_name override
        if self.flight.unit_type.use_f15e_waypoint_names:
            return f"#T {resolved}"
        return resolved
