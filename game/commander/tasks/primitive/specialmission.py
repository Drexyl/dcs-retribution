from __future__ import annotations

from dataclasses import dataclass

from game.ato.flightplans.onstation import flight_to_protect
from game.ato.flighttype import FlightType
from game.commander.missionproposals import EscortType
from game.commander.tasks.packageplanningtask import PackagePlanningTask
from game.commander.theaterstate import TheaterState
from game.theater import MissionTarget
from game.utils import meters

#: Those that go where air defenses are.
INTO_DANGER = frozenset(
    {
        FlightType.SCUD_HUNT,
        FlightType.SURVEILLANCE,
        FlightType.SPECIAL_FORCES,
        FlightType.FAC_A,
        FlightType.MEDEVAC,
    }
)
HELICOPTERS = frozenset({FlightType.MEDEVAC, FlightType.SPECIAL_FORCES})


@dataclass
class PlanSpecialMission(PackagePlanningTask[MissionTarget]):
    task: FlightType
    size: int = 1

    def preconditions_met(self, state: TheaterState) -> bool:
        if (self.task, self.target) not in state.special_missions:
            return False
        # Without asking for those in the way to be destroyed, like reconnaissance.
        if self.task in INTO_DANGER and any(
            self._get_weighted_threat_range(threat, state) < meters(0)
            for threat in self.iter_iads_threats(state)
        ):
            return False
        coalition = state.context.coalition
        if self.task is FlightType.HVA_CAP and (
            flight_to_protect(coalition, self.target.position) is None
        ):
            return False
        # Failing to plan a package orders aircraft for it. These aren't worth that.
        if not coalition.air_wing.best_squadrons_for(
            self.target,
            self.task,
            self.size,
            heli=self.task in HELICOPTERS,
            this_turn=True,
        ):
            return False
        return super().preconditions_met(state)

    def apply_effects(self, state: TheaterState) -> None:
        # One of each kind.
        state.special_missions = [
            (task, target)
            for task, target in state.special_missions
            if task is not self.task
        ]
        super().apply_effects(state)

    def propose_flights(self) -> None:
        self.propose_flight(self.task, self.size)
        if self.task in INTO_DANGER:
            self.propose_flight(
                FlightType.ESCORT, 2, EscortType.AirToAir, optional=True
            )
