import logging
from typing import Any, Type

from dcs.point import MovingPoint
from dcs.task import (
    ActivateBeaconCommand,
    ControlledTask,
    EngageTargets,
    EngageTargetsInZone,
    OrbitAction,
    Tanker,
    Targets,
    TargetType,
    SetUnlimitedFuelCommand,
)

from game.ato import FlightType
from game.ato.flightplans.patrolling import PatrollingFlightPlan
from ._helper import create_stop_orbit_trigger
from .pydcswaypointbuilder import PydcsWaypointBuilder

#: What flights that hunt or guard on the ground may attack.
GROUND_TARGETS: dict[FlightType, list[Type[TargetType]]] = {
    FlightType.KILLBOX: [Targets.All.GroundUnits, Targets.All.Air.Helicopters],
    FlightType.SCUD_HUNT: [Targets.All.GroundUnits],
    FlightType.CONVOY_ESCORT: [Targets.All.GroundUnits, Targets.All.Air.Helicopters],
}


class RaceTrackBuilder(PydcsWaypointBuilder):
    def add_tasks(self, waypoint: MovingPoint) -> None:
        flight_plan = self.flight.flight_plan

        # Unlimited fuel option : disable at racetrack start. Must be first option to work.
        if self.flight.squadron.coalition.game.settings.ai_unlimited_fuel:
            if waypoint.tasks and isinstance(
                waypoint.tasks[0], SetUnlimitedFuelCommand
            ):
                waypoint.tasks[0] = SetUnlimitedFuelCommand(False)
            else:
                waypoint.tasks.insert(0, SetUnlimitedFuelCommand(False))

        # EW Script 3.0: open the AI jamming window
        self.ewscript3_window(waypoint, True)

        if not isinstance(flight_plan, PatrollingFlightPlan):
            flight_plan_type = flight_plan.__class__.__name__
            logging.error(
                f"Cannot create race track for {self.flight} because "
                f"{flight_plan_type} does not define a patrol."
            )
            return

        # Start Defensive Jamming for all flights
        settings = self.flight.coalition.game.settings
        ai_jammer = settings.plugin_option("ewrj.ai_jammer_enabled")
        if settings.plugins.get("ewrj") and ai_jammer:
            self.defensive_jamming(waypoint, "start")
            self.offensive_jamming(waypoint, "start")

        # NB: It's important that the engage task comes before the orbit task.
        # Though they're on the same waypoint, if the orbit task comes first it
        # is their first priority and they will not engage any targets because
        # they're fully focused on orbiting. If the STE task is first, they will
        # engage targets if available and orbit if they find nothing to shoot.
        if self.flight.flight_type is FlightType.REFUELING:
            self.configure_refueling_actions(waypoint)

        # TODO: Move the properties of this task into the flight plan?
        # CAP is the only current user of this so it's not a big deal, but might
        # be good to make this usable for things like BAI when we add that
        # later.
        cap_types = {
            FlightType.BARCAP,
            FlightType.TARCAP,
            FlightType.HVA_CAP,
            FlightType.INTERCEPTION,
        }
        if self.flight.flight_type in cap_types:
            engagement_distance = int(flight_plan.engagement_distance.meters)
            waypoint.tasks.append(
                EngageTargets(
                    max_distance=engagement_distance,
                    targets=[
                        Targets.All.Air,
                        Targets.All.Missile.AntishipMissiles,
                        Targets.All.Missile.CruiseMissiles,
                    ],
                )
            )

        elif self.flight.flight_type in GROUND_TARGETS:
            middle = (
                flight_plan.layout.patrol_start.position
                + flight_plan.layout.patrol_end.position
            ) / 2
            waypoint.tasks.append(
                EngageTargetsInZone(
                    position=middle,
                    radius=int(self._engagement_radius(flight_plan)),
                    targets=GROUND_TARGETS[self.flight.flight_type],
                )
            )

        orbit = OrbitAction(
            altitude=waypoint.alt,
            pattern=OrbitAction.OrbitPattern.RaceTrack,
            speed=int(flight_plan.patrol_speed.kph),
        )

        racetrack = ControlledTask(orbit)
        self.set_waypoint_tot(waypoint, flight_plan.patrol_start_time)
        elapsed = int((flight_plan.patrol_end_time - self.now).total_seconds())
        racetrack.stop_after_time(elapsed)
        # What follows is some code to cope with the broken 'stop after time' condition
        create_stop_orbit_trigger(racetrack, self.package, self.mission, elapsed)
        # end of hotfix
        waypoint.add_task(racetrack)

    @staticmethod
    def _engagement_radius(flight_plan: PatrollingFlightPlan[Any]) -> float:
        """In meters around the middle of the racetrack."""
        layout = flight_plan.layout
        length = layout.patrol_start.position.distance_to_point(
            layout.patrol_end.position
        )
        # At least everything that is close to the track itself.
        return max(flight_plan.engagement_distance.meters, length / 2 + 5000)

    def configure_refueling_actions(self, waypoint: MovingPoint) -> None:
        waypoint.add_task(Tanker())

        tanker_info = self.mission_data.tankers[-1]
        tacan = tanker_info.tacan
        if self.flight.unit_type.dcs_unit_type.tacan and tacan:
            if self.flight.tcn_name is None:
                cs = tanker_info.callsign[:-2]
                csn = tanker_info.callsign[-1]
                tacan_callsign = {
                    "Texaco": "TX",
                    "Arco": "AC",
                    "Shell": "SH",
                }.get(cs)
                if tacan_callsign:
                    tacan_callsign = tacan_callsign + csn
                else:
                    tacan_callsign = cs[0:2] + csn
            else:
                tacan_callsign = self.flight.tcn_name

            waypoint.add_task(
                ActivateBeaconCommand(
                    tacan.number,
                    tacan.band.value,
                    tacan_callsign.upper(),
                    bearing=True,
                    unit_id=self.group.units[0].id,
                    aa=True,
                    tanker=True,
                )
            )
