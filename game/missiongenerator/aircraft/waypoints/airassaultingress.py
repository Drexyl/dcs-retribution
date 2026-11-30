from dcs.point import MovingPoint
from dcs.task import CarpetBombing, ControlledTask, Expend, WeaponType

from game.ato.flightplans.airassault import AirAssaultLayout
from game.utils import knots, meters
from pydcs_extensions.hercules.hercules import Hercules
from .pydcswaypointbuilder import PydcsWaypointBuilder

# The AI releases the paratroopers about this far before the point it is told to bomb.
RELEASE_LEAD = meters(1800)
# Where the middle of the drop should be, short of the target. The CTLD target zone has
# a radius of 2500 m, so most of the paratroopers land just outside it.
DROP_DISTANCE = meters(3100)
DROP_LENGTH = meters(1200)


class AirAssaultIngressBuilder(PydcsWaypointBuilder):
    def add_tasks(self, waypoint: MovingPoint) -> None:
        self.register_special_ingress_points()
        air_drop = self.group.units[0].unit_type in [Hercules]
        if air_drop:
            waypoint.speed = knots(200).meters_per_second
            waypoint.speed_locked = True
            waypoint.ETA_locked = False
            tgt = self.flight.package.target.position
            layout = self.flight.flight_plan.layout
            assert isinstance(layout, AirAssaultLayout)
            heading = tgt.heading_between_point(layout.ingress.position)
            tgt = tgt.point_from_heading(
                heading, DROP_DISTANCE.meters - RELEASE_LEAD.meters
            )
            bombing = CarpetBombing(
                tgt,
                weapon_type=WeaponType.Bombs,
                expend=Expend.All,
                carpet_length=DROP_LENGTH.meters,
            )
            # pydcs treats an attack quantity of 1 as "no limit", which lets the AI come
            # back for another pass after the paratroopers are gone.
            bombing.params["attackQtyLimit"] = True
            # The Hercules cargo plugin raises the flag shortly after the drop, so the
            # flight heads home even if the AI doesn't consider its attack finished.
            air_drop_task = ControlledTask(bombing)
            air_drop_task.stop_if_user_flag(f"airdrop-{self.group.name}", True)
            waypoint.add_task(air_drop_task)
