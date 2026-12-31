from dcs.point import MovingPoint
from dcs.task import Land

from .pydcswaypointbuilder import PydcsWaypointBuilder

#: Seconds on the ground.
LANDED_FOR = 90


class FieldLandingBuilder(PydcsWaypointBuilder):
    def add_tasks(self, waypoint: MovingPoint) -> None:
        settings = self.flight.coalition.game.settings
        waypoint.add_task(
            Land(
                waypoint.position,
                duration=LANDED_FOR,
                combat_landing=settings.use_ai_combat_landing,
            )
        )
